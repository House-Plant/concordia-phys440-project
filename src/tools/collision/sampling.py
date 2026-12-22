"""Numerical collision sampling, separated from the original physical model.

Uses the previously validated kernels without altering their formulas. Compiled
grouping is exact for identical length-dependent coefficients; tau leaping
is approximate and requires its separate survival and exposure policy.
"""

import numpy as np

from tools.core.compiled_kernels import grouped_collisions, leaped_collisions


def sample_compiled_step(self, state, mode):
    if mode not in ("compiled", "hybrid"):
        raise ValueError(f"Unknown collision sampling mode: {mode}")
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
        for shell, entities in enumerate(self._entities):
            # The original collision_opt_2 methods are the only source of
            # cross sections, enabled categories and avoidance coefficients.
            enabled, rates = self.get_collision_channels(state, entities, shell)
            full = np.zeros(len(channels))
            for (i, j), coefficient in zip(enabled, rates):
                index = i * ne - i * (i - 1) // 2 + j - i
                full[index] = coefficient
            coefficients.append(full)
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
    if mode == "hybrid" and getattr(self.config, "adaptive_hybrid", False):
        # Each individual A/M pair rate is <= its entire length-group rate.
        # If no inactive group could reach the minimum, no full-bin channel
        # can leap. Grouped SSA then has the same conditional event law, with
        # the same survivor policy but different draw order.
        groups = np.column_stack((counts[:, :2], state.debris_counts.sum(axis=2)))
        pairs = groups[:, :, None].astype(float) * groups[:, None, :]
        diagonal = np.arange(groups.shape[1])
        pairs[:, diagonal, diagonal] = groups.astype(float) * (groups - 1) / 2
        upper = pairs[:, 1:, 1:] * self._group_coefficients[:, 1:, 1:] * state.dt
        if not np.any(upper >= getattr(self.config, "bulk_minimum", 32)):
            mode = "compiled"
    if mode == "hybrid":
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
    else:
        tally, order, used = grouped_collisions(
            self._group_coefficients,
            counts,
            state.debris_counts.shape[2],
            state.dt,
            state.rng("collision"),
            consumed,
        )
    collisions = state.collisions_this_step
    collisions.clear()
    for s in range(len(counts)):
        for k in order[s, : used[s]]:
            collisions[self._keys[s][k]] = int(tally[s, k])

