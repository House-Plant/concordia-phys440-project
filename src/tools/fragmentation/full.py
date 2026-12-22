"""Current default NASA SBM/disabling rules with compiled breakup generation.

Physical basis: Johnson et al. (2001), doi:10.1016/S0273-1177(01)00423-9;
Krisko (2011), printed pp. 4--5:
https://orbitaldebris.jsc.nasa.gov/quarterly-news/pdfs/odqnv15i4.pdf .
These support the size/A-M laws, impact classification and reference mass, not
our bulk Gaussian/count closure or its numerical thresholds.

Active hits deliberately use inherited process_collision_pair/crater_target and
disabling_probability. This carries the default's NASA OTPS (2024), Appendix A,
Fig. A-1 assumption (1 mm: 0.01%, 1 cm: 10%, 10 cm: 100% mission loss):
https://ntrs.nasa.gov/citations/20240003484 . The default's log-log interpolation,
geometric bin-centre projectile length and application to the whole collision
area approximate bus-impact exposure; these are not measured fleet probabilities.

Shared grid closure: representative size/mass/A-M cells, parent-size caps, end-bin
assignment of A-M tails and same-shell fragment deposition without delta-v.
Thus even individual-event mode is exact only relative to this discretized
model. See reports/acceleration_assumptions.md for the remaining limitations.
"""

from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

import numpy as np
from numba.typed import List

from tools.reference.fragmentation_opt_3 import (
    FragmentationModule as ReferenceFragmentation,
)

from .binomial_tables import prepare
from tools.core.compiled_kernels import breakups, common_fragmentation


class FragmentationModule(ReferenceFragmentation):
    def _prefer_batch(self, state, collisions):
        # Scheduling thresholds are performance heuristics only. Both strategies
        # use the SAME shell streams/order; no events are discarded here.
        explicit = getattr(self.config, "batch_shells", None)
        if explicit is not None:
            return explicit
        numbers = np.array([n for pair, n in collisions])
        if numbers.sum() < 10000:
            return True
        if not getattr(self.config, "hybrid", False):
            return False
        counts = np.column_stack(
            (
                state.active_counts.sum(1),
                state.derelict_counts.sum(1),
                state.debris_counts.reshape(len(state.active_counts), -1),
            )
        )
        masses = np.column_stack(
            (
                state.active_total_mass_kg.sum(1),
                state.derelict_total_mass_kg.sum(1),
                state.debris_total_mass_kg.reshape(len(state.active_counts), -1),
            )
        )
        means = np.divide(masses, counts, out=np.zeros_like(masses), where=counts > 0)
        nq = state.debris_counts.shape[2]

        def index(e):
            return (
                0
                if e[0] == "active"
                else (1 if e[0] == "derelict" else 2 + e[2] * nq + e[3])
            )

        work = 0
        for (a, b), n in collisions:
            ma, mb = means[a[1], index(a)], means[b[1], index(b)]
            target, projectile = max(ma, mb), min(ma, mb)
            if target <= 0:
                continue
            speed = state.relative_speed_m_s[a[1]]
            reference = (
                target + projectile
                if 0.5 * projectile * speed**2 / target >= self.catastrophic_threshold
                else projectile * (speed / 1000.0) ** 2
            )
            if (
                n < getattr(self.config, "bulk_minimum", 512)
                or reference > getattr(self.config, "bulk_mass_limit_kg", 0.01)
                or reference < 2**-22
                or a[0] == "active"
                or b[0] == "active"
            ):
                work += n
        return work < 5000

    def new_tally(self, state):
        tally = super().new_tally(state)
        tally["bulk_breakups"] = 0
        return tally

    def print_summary(self, state=None, run_time_s=None):
        super().print_summary(state, run_time_s)
        if self.totals and self.totals["bulk_breakups"]:
            print(
                f"Bulk small-impact breakups: {self.totals['bulk_breakups']:,}. "
                "Largest-single-breakup diagnostic covers individually sampled events only."
            )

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
        if not hasattr(self, "_responses"):
            if (
                getattr(self.config, "hybrid", False)
                and self.enforce_mass_conservation
                and self.clip_area_to_mass_to_edges
            ):
                from .responses import prepare_responses

                self._responses = prepare_responses(
                    self,
                    state,
                    int(getattr(self.config, "response_resolution", 64)),
                    int(getattr(self.config, "response_samples", 32768)),
                    int(getattr(self.config, "response_seed", 731)),
                    float(getattr(self.config, "bulk_mass_limit_kg", 0.01)),
                )
            else:
                self._responses = (
                    np.empty((0, 0, 0)),
                    np.empty((0, 0, 0, 0)),
                    np.zeros(len(self._lengths), dtype=np.int64),
                    -1408,
                    64,
                )
        collisions = list(state.collisions_this_step.items())
        workers = int(getattr(self.config, "parallel_shells", 0))
        if workers and self._prefer_batch(state, collisions):
            if not hasattr(self, "_shell_rngs"):
                self._shell_rngs = List(
                    [
                        state.random_streams.get_shell(self.rng_component, s)
                        for s in range(ns)
                    ]
                )
            results = [
                self._process_collisions(
                    state, collisions, state.rng(self.rng_component), self._shell_rngs
                )
            ]
        elif workers:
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

            # Shells interact only in the later atmosphere stage. Each job owns
            # disjoint shell cells and a distinct Generator (never a shared RNG).
            # Basis: NumPy SeedSequence parallel streams and Numba Generator
            # thread-safety limitations, https://numpy.org/doc/stable/reference/
            # random/parallel.html and https://numba.readthedocs.io/en/stable/
            # reference/numpysupported.html#generator-objects . Shell seeding
            # preserves the law, but changes trajectories vs one global stream.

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
        state.pop("_responses", None)
        state.pop("_shell_rngs", None)
        return state

    def _process_collisions(self, state, collisions, rng, streams=None):
        ns, nl, nq = state.debris_counts.shape
        summary = self.new_tally(state)

        def index(e):
            return {"active": 0, "derelict": 1}.get(e[0], 2 + e[2] * nq + e[3])

        pairs = np.array(
            [(a[1], index(a), index(b)) for (a, b), n in collisions], dtype=np.int64
        ).reshape(-1, 3)
        numbers = np.array([n for pair, n in collisions], dtype=np.int64)
        new_debris = np.zeros_like(state.debris_counts)
        counters = np.zeros(13)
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
                *self._responses,
                int(getattr(self.config, "bulk_minimum", 512)),
                float(getattr(self.config, "bulk_mass_limit_kg", 0.01)),
                streams,
                summary["collision_events_by_shell"],
            )
            if cursor < len(numbers):
                # Keep default age selection and the size-dependent disabling
                # law together; bulk/common kernels never disable spacecraft.
                (a, b), n = collisions[cursor]
                self.process_collision_pair(
                    state,
                    a,
                    b,
                    n,
                    rng if streams is None else streams[a[1]],
                    new_debris,
                    summary,
                )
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
            "bulk_breakups",
        )
        for i, name in enumerate(names):
            value = float(counters[i]) if i in (9, 10, 11) else int(counters[i])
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
        # Exact algebra for the configured SBM N = c*M**exponent*L**slope
        # (Johnson/Krisko above), not a fitted response or rounded mass cache.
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
        # Same pooled tracked mean as the current default. Within-cell mass
        # variability is unresolved; representative fragment/drag masses remain
        # a separate shared histogram approximation.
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
