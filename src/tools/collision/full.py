"""Compiled collision sampling with the current default's physical coefficients.

The inherited avoidance law is MOCAT Eq. 2 (radius in metres):
https://arxiv.org/html/2408.15025v1#S2.SS2 . It assumes every active object is
controlled; its efficacy parameters are scenario choices, not measured fleet
success rates. Evaluate it at the same representative bin radii as the default,
without integrating the curve across each broad size bin.

SSA/grouping preserve the configured collision law; hybrid tau leaps approximate
it. Numerical limitations and sources are annotated in kernels.py and
reports/acceleration_assumptions.md.
"""

import numpy as np

from tools.reference.collision_opt import CollisionModule as ReferenceCollision

from tools.core.compiled_kernels import (
    all_collisions,
    collision_events,
    grouped_collisions,
    leaped_collisions,
)


class CollisionModule(ReferenceCollision):
    def step(self, state):
        if not np.isfinite(state.dt) or state.dt <= 0:
            raise ValueError("Timestep must be finite and positive.")
        if not hasattr(self, "_all_channels"):
            # Geometry, speeds, enabled categories and avoidance parameters are
            # fixed for an instance, just as in the reference channel cache.
            # Construct a fresh module when any of those inputs change.
            ns, nl, nq = state.debris_counts.shape
            self._entities = [
                [("active", s, 0, 0), ("derelict", s, 0, 0)]
                + [
                    ("debris", s, length_bin, q)
                    for length_bin in range(nl)
                    for q in range(nq)
                ]
                for s in range(ns)
            ]
            ne = 2 + nl * nq
            channels = np.array(
                [(i, j) for i in range(ne) for j in range(i, ne)], dtype=np.int64
            )
            coefficients = []
            for s in range(ns):
                radii = [self.get_collision_radius(state, e) for e in self._entities[s]]
                coefficients.append(
                    [
                        self.collision_rate(
                            1,
                            self.collision_cross_section(radii[i], radii[j]),
                            state.relative_speed_m_s[s],
                            state.shell_volumes_m3[s],
                        )
                        * (
                            1
                            - self.avoidance_probability(
                                self._entities[s][i][0],
                                self._entities[s][j][0],
                                radii[i],
                                radii[j],
                            )
                        )
                        if self.collision_enabled(
                            self._entities[s][i], self._entities[s][j]
                        )
                        else 0.0
                        for i, j in channels
                    ]
                )
            self._all_channels = channels
            self._all_coefficients = np.asarray(coefficients)
            group_indices = [0, 1, *range(2, ne, nq)]
            self._group_coefficients = np.zeros((ns, 2 + nl, 2 + nl))
            for gi, i in enumerate(group_indices):
                for gj, j in enumerate(group_indices[gi:], gi):
                    k = i * ne - i * (i - 1) // 2 + j - i
                    self._group_coefficients[:, gi, gj] = self._all_coefficients[:, k]
            self._keys = [
                [tuple(sorted((entities[i], entities[j]))) for i, j in channels]
                for entities in self._entities
            ]
        counts = np.column_stack(
            (
                state.active_counts.sum(axis=1),
                state.derelict_counts.sum(axis=1),
                state.debris_counts.reshape(len(state.active_counts), -1),
            )
        )
        consumed = np.ones(
            (len(counts), counts.shape[1], counts.shape[1]), dtype=np.bool_
        )
        if getattr(self.config, "reuse_surviving_targets", False):
            # Numerical policy beyond the default's one-reservation-per-step
            # sampler: a noncatastrophic inactive target may be struck again.
            # Use pooled tracked mean masses, holding classification fixed for
            # this collision stage. Cratering can change it in fragmentation;
            # the exposure guard below only limits its EXPECTED change.
            model = state.fragmentationModule
            masses = np.column_stack(
                (
                    state.active_total_mass_kg.sum(axis=1),
                    state.derelict_total_mass_kg.sum(axis=1),
                    state.debris_total_mass_kg.reshape(len(counts), -1),
                )
            )
            means = np.divide(
                masses, counts, out=np.zeros_like(masses), where=counts > 0
            )
            a, b = means[:, :, None], means[:, None, :]
            energy = np.divide(
                0.5 * b * state.relative_speed_m_s[:, None, None] ** 2,
                a,
                out=np.full(consumed.shape, np.inf),
                where=a > 0,
            )
            consumed[:, 1:, :] = ~(
                (a[:, 1:, :] >= b) & (energy[:, 1:, :] < model.catastrophic_threshold)
            )
        if getattr(self.config, "hybrid", False):
            exposure = consumed.astype(float)
            # Krisko (2011), pp. 4--5: M = mp * v[km/s]**2 for cratering.
            # https://orbitaldebris.jsc.nasa.gov/quarterly-news/pdfs/odqnv15i4.pdf
            # Bound expected mass exposure as well as depletion. epsilon is a
            # local heuristic, not a bound on global trajectory/forecast error.
            if not getattr(self.config, "reuse_surviving_targets", False):
                raise ValueError("hybrid mode requires reuse_surviving_targets")
            crater = np.divide(
                b * (state.relative_speed_m_s[:, None, None] / 1000.0) ** 2,
                a,
                out=np.zeros(consumed.shape),
                where=a > 0,
            )
            exposure[~consumed] = np.minimum(1.0, crater[~consumed])
            tally, order, used, bulk = leaped_collisions(
                self._all_channels,
                self._all_coefficients,
                counts,
                state.dt,
                state.rng("collision"),
                consumed,
                exposure,
                float(getattr(self.config, "leap_epsilon", 0.005)),
                int(getattr(self.config, "bulk_minimum", 256)),
            )
            self.bulk_events = getattr(self, "bulk_events", 0) + bulk
        elif getattr(self.config, "group_area_to_mass_bins", True):
            tally, order, used = grouped_collisions(
                self._group_coefficients,
                counts,
                state.debris_counts.shape[2],
                state.dt,
                state.rng("collision"),
                consumed,
            )
        else:
            tally, order, used = all_collisions(
                self._all_channels,
                self._all_coefficients,
                counts,
                state.dt,
                state.rng("collision"),
            )
        collisions = state.collisions_this_step
        collisions.clear()
        for s in range(len(counts)):
            for k in order[s, : used[s]]:
                collisions[self._keys[s][k]] = int(tally[s, k])

    def get_shell_entities(self, state, shell):
        debris = state.debris_counts[shell]
        indices = np.flatnonzero(debris)
        entities = []
        counts = []
        for name in ("active", "derelict"):
            number = int(getattr(state, name + "_counts")[shell].sum())
            if number:
                entities.append((name, shell, 0, 0))
                counts.append(number)
        width = debris.shape[1]
        entities.extend(
            ("debris", shell, int(k // width), int(k % width)) for k in indices
        )
        counts.extend(debris.ravel()[indices])
        return entities, np.asarray(counts, dtype=np.int64)

    def sample_shell_collisions(self, state, shell, rng):
        entities, counts = self.get_shell_entities(state, shell)
        channels, coefficients = self.get_collision_channels(state, entities, shell)
        tally, order = collision_events(channels, coefficients, counts, state.dt, rng)
        return {
            tuple(sorted((entities[channels[k, 0]], entities[channels[k, 1]]))): int(
                tally[k]
            )
            for k in order
        }
