"""NASA SBM and opt_3's mass rules with compiled breakup generation."""

from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

import numpy as np

from tools.test_tools.fragmentation_opt_3 import (
    FragmentationModule as ReferenceFragmentation,
)

from .binomial_tables import prepare
from .kernels import breakups, common_fragmentation


class FragmentationModule(ReferenceFragmentation):
    def step(self, state):
        start_time = perf_counter()
        if self.area_to_mass_probabilities is None:
            self.build_area_to_mass_table(state)
        if self.totals is None:
            self.totals = self.new_tally(state)
        ns, nl, nq = state.debris_counts.shape
        if not hasattr(self, "_pair_weights"):
            self._lengths = np.array(
                [
                    self.entity_length(state, ("active", 0, 0, 0)),
                    self.entity_length(state, ("derelict", 0, 0, 0)),
                    *np.repeat(state.length_edges_m[1:], nq),
                ]
            )
            weights, tops = [], []
            for length in self._lengths:
                cap = (
                    min(length, self.power_law_max_length)
                    if self.cap_length_at_parent_size
                    else self.power_law_max_length
                )
                weights.append(
                    self.expected_fragments_per_length_bin(
                        state.length_edges_m, 1.0, cap
                    )
                )
                top = nl - 1
                if self.cap_length_at_parent_size:
                    while top > 0 and state.length_edges_m[top] >= length:
                        top -= 1
                tops.append(top)
            self._pair_weights = np.asarray(weights)
            self._tops = np.asarray(tops, dtype=np.int64)
            self._order = np.column_stack(
                (self.heaviest_length_bin, self.heaviest_area_to_mass_bin)
            )
        if not hasattr(self, "_cdf_tables"):
            self._cdf_tables = prepare(
                self._pair_weights, self.area_to_mass_probabilities
            )
        collisions = list(state.collisions_this_step.items())
        workers = int(getattr(self.config, "parallel_shells", 0))
        if workers:
            if not hasattr(self, "_executor"):
                self._executor = ThreadPoolExecutor(max_workers=workers)
            groups = [[] for _ in range(ns)]
            for pair, n in collisions:
                groups[pair[0][1]].append((pair, n))
            jobs = [
                (group, state.random_streams.get_shell(self.rng_component, s))
                for s, group in enumerate(groups)
                if group
            ]

            def process(job):
                return self._process_collisions(state, *job)

            # Thread setup costs dominate tiny batches; shell streams and results
            # are identical whether these jobs execute serially or concurrently.
            results = (
                list(self._executor.map(process, jobs))
                if sum(state.collisions_this_step.values()) >= 2000
                else list(map(process, jobs))
            )
        else:
            results = [
                self._process_collisions(
                    state, collisions, state.rng(self.rng_component)
                )
            ]
        summary = self.new_tally(state)
        for debris, tally in results:
            self.add_debris_to_state(state, debris)
            self.add_tally(summary, tally)
        summary.update(time=state.time, dt=state.dt)
        summary["fragmentation_time_s"] = perf_counter() - start_time
        self.last_step = summary
        self.add_tally(self.totals, summary)

    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop("_executor", None)
        state.pop("_cdf_tables", None)
        state.pop("_sample_tables", None)
        return state

    def _process_collisions(self, state, collisions, rng):
        ns, nl, nq = state.debris_counts.shape
        summary = self.new_tally(state)

        def index(e):
            return {"active": 0, "derelict": 1}.get(e[0], 2 + e[2] * nq + e[3])

        pairs = np.array(
            [(a[1], index(a), index(b)) for (a, b), n in collisions], dtype=np.int64
        ).reshape(-1, 3)
        numbers = np.array([n for pair, n in collisions], dtype=np.int64)
        new_debris = np.zeros_like(state.debris_counts)
        counters = np.zeros(12)
        types = np.zeros((3, 3, 2), dtype=np.int64)
        per_shell = np.zeros(ns, dtype=np.int64)
        per_length = np.zeros(nl, dtype=np.int64)
        cursor = 0
        while cursor < len(numbers):
            cursor = common_fragmentation(
                pairs,
                numbers,
                cursor,
                state.debris_counts,
                state.debris_total_mass_kg,
                state.derelict_counts,
                state.derelict_total_mass_kg,
                new_debris,
                state.debris_mass_kg,
                state.relative_speed_m_s,
                self._lengths,
                self._pair_weights,
                self._tops,
                self.area_to_mass_probabilities,
                self.area_to_mass_cumulative,
                self._order,
                self.catastrophic_threshold,
                self.mass_exponent,
                self.fragment_count_sampling == "fixed",
                self.enforce_mass_conservation,
                self.clip_area_to_mass_to_edges,
                counters,
                types,
                per_shell,
                per_length,
                rng,
                *self._cdf_tables,
            )
            if cursor < len(numbers):
                (a, b), n = collisions[cursor]
                self.process_collision_pair(state, a, b, n, rng, new_debris, summary)
                cursor += 1
        names = (
            "collisions",
            "catastrophic_events",
            "noncatastrophic_events",
            "skipped_events",
            "destroyed_debris",
            "fragments_added",
            "fragments_removed_for_mass",
            "large_fragments_added",
            "largest_breakup_fragments",
            "mass_removed_kg",
            "fragment_mass_added_kg",
            "satellite_crater_mass_kg",
        )
        for i, name in enumerate(names):
            value = int(counters[i]) if i < 9 else float(counters[i])
            if i == 8:
                summary[name] = max(summary[name], value)
            else:
                summary[name] += value
        populations = ("active", "derelict", "debris")
        for i in range(3):
            for j in range(3):
                if types[i, j].sum():
                    name = populations[i] + "-" + populations[j]
                    tally = summary["events_by_type"].setdefault(name, [0, 0])
                    tally[0] += int(types[i, j, 0])
                    tally[1] += int(types[i, j, 1])
        summary["fragments_per_shell"] += per_shell
        summary["fragments_per_length_bin"] += per_length
        return new_debris, summary

    def sample_breakups(
        self,
        state,
        reference_mass,
        mass_budget,
        events,
        power_law_cap,
        large_fragment_cap,
        rng,
        summary,
    ):
        # The power law factorizes exactly in mass; don't cache floating mass keys.
        if not hasattr(self, "_weights"):
            self._weights = {}
        if power_law_cap not in self._weights:
            self._weights[power_law_cap] = self.expected_fragments_per_length_bin(
                state.length_edges_m, 1.0, power_law_cap
            )
        expected = self._weights[power_law_cap] * reference_mass**self.mass_exponent
        top = len(state.length_edges_m) - 2
        if large_fragment_cap is not None:
            while top > 0 and state.length_edges_m[top] >= large_fragment_cap:
                top -= 1
        order = np.column_stack(
            (self.heaviest_length_bin, self.heaviest_area_to_mass_bin)
        )
        if not hasattr(self, "_sample_tables"):
            self._sample_tables = {}
        if power_law_cap not in self._sample_tables:
            self._sample_tables[power_law_cap] = prepare(
                self._weights[power_law_cap][None], self.area_to_mass_probabilities
            )
        cdfs, length_ids, area_ids = self._sample_tables[power_law_cap]
        clouds, largest, removed, added = breakups(
            expected,
            self.area_to_mass_probabilities,
            self.area_to_mass_cumulative,
            state.debris_mass_kg,
            order,
            events,
            mass_budget,
            top,
            self.fragment_count_sampling == "fixed",
            self.enforce_mass_conservation,
            self.clip_area_to_mass_to_edges,
            rng,
            cdfs,
            length_ids[0],
            area_ids,
        )
        summary["largest_breakup_fragments"] = max(
            summary["largest_breakup_fragments"], largest
        )
        summary["fragments_removed_for_mass"] += removed
        summary["large_fragments_added"] += added
        return clouds

    @staticmethod
    def entity_mass(state, entity):
        population, shell, length_bin, q = entity
        counts = getattr(state, population + "_counts")
        masses = getattr(state, population + "_total_mass_kg")
        if population == "debris":
            n = counts[shell, length_bin, q]
            return float(masses[shell, length_bin, q] / n) if n else 0.0
        n = counts[shell].sum()
        return float(masses[shell].sum() / n) if n else 0.0

    @staticmethod
    def possible_events(state, target, projectile, number_of_events, catastrophic):
        def count(e):
            c = getattr(state, e[0] + "_counts")
            return int(c[e[1:]]) if e[0] == "debris" else int(c[e[1]].sum())

        a, b = count(target), count(projectile)
        if target == projectile:
            possible = a // 2 if catastrophic else a - 1
        else:
            possible = min(a, b) if catastrophic else (b if a else 0)
        return max(0, min(number_of_events, possible))

    def remove_objects(self, state, entity, number, rng, summary):
        if entity[0] != "debris":
            return super().remove_objects(state, entity, number, rng, summary)
        index = entity[1:]
        count = state.debris_counts[index]
        if number < 0 or number > count:
            raise ValueError("Invalid debris removal")
        mass = state.debris_total_mass_kg[index] * (number / count) if count else 0.0
        state.debris_counts[index] -= number
        state.debris_total_mass_kg[index] -= mass
        summary["destroyed_debris"] += number
        return float(mass)

    @staticmethod
    def add_debris_to_state(state, new_debris):
        state.debris_counts += new_debris
        state.debris_total_mass_kg += new_debris * state.debris_mass_kg
