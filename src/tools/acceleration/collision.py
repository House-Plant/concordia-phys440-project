"""The existing depletion-aware collision SSA, executed in compiled code."""

import numpy as np

from tools.test_tools.collision_opt import CollisionModule as ReferenceCollision

from .kernels import all_collisions, collision_events, grouped_collisions


class CollisionModule(ReferenceCollision):
    def step(self, state):
        if not np.isfinite(state.dt) or state.dt <= 0:
            raise ValueError("Timestep must be finite and positive.")
        if not hasattr(self, "_all_channels"):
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
        if getattr(self.config, "group_area_to_mass_bins", True):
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
