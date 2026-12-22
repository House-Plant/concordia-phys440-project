"""
File name: fragmentation.py
Written by: Sabrina Buonamici #40287448
Description:

Implements the NASA Standard Breakup Model (Johnson et al. 2001) with the mass
conservation rules of Krisko, "Proper Implementation of the 1998 NASA Breakup
Model", Orbital Debris Quarterly News 15-4 (2011), pages 4-5.

Collisions are sampled by the collision module, which also owns and resets
state.collisions_this_step every step. This module only reads that tally and
breaks up the objects involved.

For every collision pair stored in state.collisions_this_step, the following code:

    1. Looks up the two object's masses and the shell's relative speed.

    2. Decides if the collision is catastrophic using the specific energy E* = (1/2) m_p v^2 / m_t compared to 40 J/g.

    3. Picks the reference mass M of the breakup:
        catastrophic: M = m_t + m_p (kg), both objects are destroyed
        non-catastrophic: M = m_p * (v in km/s)^2 (kg), the projectile is destroyed and the rest of M is dug out of the target (crater)

    4. Samples fragments from the smallest length edge up to 1 m from
        N(>= L_c) = 0.1 * M^0.75 * L_c^(-1.71)

    5. Splits each length bin into area-to-mass bins using the NASA SBM area-to-mass distribution for spacecraft fragments.

    6. Conserves mass (Krisko 2011):
        - if the power law fragments weigh more than M, the heaviest ones are removed
        - the mass still missing is deposited as a few large fragments (the biggest pieces that fit)
        - non-catastrophic: the target keeps the rest of its mass as a cratered remnant
    7. Removes destroyed objects, turns hit active satellites into derelicts, and adds the new fragments to the debris histogram.

Speed: all the events of the same collision pair are sampled together with arrays,
instead of one event at a time, and all fragments are added to the state in one call per step.

    Fragments are placed in the shell where the collision happened. Atmospheric decay is responsible for moving them afterwards.
"""

import math
import time
import warnings
from pathlib import Path
from runpy import run_path

import numpy as np

from tools.core.state import SimulationState

# Default settings, can be overriden by the module config
Default_Config = {
    # Name of stream requested from state.rng()
    "rng_component": "fragmentation",
    # Catastrophic threshold on specific energy: 40 J/g = 40 000 J/kg
    "catastrophic_threshold_JperKg": 40000.0,
    # Power law N(>= L_c) = coefficient * M ^ mass_exponent * L_c ^ length_exponent
    "fragment_coefficient": 0.1,
    "mass_exponent": 0.75,
    "length_exponent": -1.71,
    # The power law is used up to this length (Krisko 2011: 1 m). Larger fragments come from the mass conservation step
    "power_law_max_length_m": 1.0,
    # How the number of fragments per breakup is chosen:
    # "fixed" -- the SBM number N, rounded stochastically (mean is exact)
    # "poisson" -- an independent Poisson draw in each length bin
    "fragment_count_sampling": "fixed",
    # Probability that a non-catastrophic hit disables an active satellite
    # (turns it into a derelict). 1.0 means every lethal hit disables it.
    "disable_probability_active": 1.0,
    # Only projectiles at least this long can disable a satellite (0.0 = any size, e.g. 0.01 = 1 cm and up)
    "disable_min_projectile_length_m": 0.0,
    # If True, fragments:
    # 1. Cannot be longer than the larger parent object
    # 2. Have exactly the mass M on average (heaviest removed if too heavy, large fragments added if too light)
    # 3. Fragments with area-to-mass outside the histogram edges are put in the first / last bin. If False, they are untracked
    "cap_length_at_parent_size": True,
    "enforce_mass_conservation": True,
    "clip_area_to_mass_to_edges": True,
    # Number of sub-intervals used inside each length bin when averaging the area-to-mass distribution (depends on L)
    "area_to_mass_substeps": 5,
    # Maximum number of events sampled together in one numpy array (limits memory use)
    "event_chunk_size": 256,
}

# Order used to name collision types, e.g. "active-debris"
Population_Order = {"active": 0, "derelict": 1, "debris": 2}


class FragmentationModule:
    """Consume collisions and apply collision-driven population changes."""

    def __init__(self, module_config):
        self.config = module_config

        # Merge the user config on top of the defaults
        self.settings = self.load_settings(module_config)

        # Copy settings into plain attributes
        self.rng_component = self.settings["rng_component"]
        self.catastrophic_threshold = float(
            self.settings["catastrophic_threshold_JperKg"]
        )
        self.fragment_coefficient = float(self.settings["fragment_coefficient"])
        self.mass_exponent = float(self.settings["mass_exponent"])
        self.length_exponent = float(self.settings["length_exponent"])
        self.power_law_max_length = float(self.settings["power_law_max_length_m"])
        self.fragment_count_sampling = self.settings["fragment_count_sampling"]
        self.disable_probability_active = float(
            self.settings["disable_probability_active"]
        )
        self.disable_min_projectile_length = float(
            self.settings["disable_min_projectile_length_m"]
        )
        self.cap_length_at_parent_size = bool(
            self.settings["cap_length_at_parent_size"]
        )
        self.enforce_mass_conservation = bool(
            self.settings["enforce_mass_conservation"]
        )
        self.clip_area_to_mass_to_edges = bool(
            self.settings["clip_area_to_mass_to_edges"]
        )
        self.area_to_mass_substeps = int(self.settings["area_to_mass_substeps"])
        self.event_chunk_size = int(self.settings["event_chunk_size"])

        # Check the settings that have a limited set of valid values
        if self.fragment_count_sampling not in ("fixed", "poisson"):
            raise ValueError("fragment_count_sampling must be 'fixed' or 'poisson'.")
        if (
            self.disable_probability_active < 0.0
            or self.disable_probability_active > 1.0
        ):
            raise ValueError("disable_probability_active must be between 0 and 1.")
        if self.area_to_mass_substeps < 1:
            raise ValueError("area_to_mass_substeps must be at least 1.")
        if self.event_chunk_size < 1:
            raise ValueError("event_chunk_size must be at least 1.")
        if self.power_law_max_length <= 0.0:
            raise ValueError("power_law_max_length_m must be positive.")

        # Tables that depend only on the histogram edges stored in the state, built once, on the first step:
        # [L, Q] probability of each area-to-mass bin, its cumulative sum, and the cells ordered from heaviest to lightest
        self.area_to_mass_probabilities = None
        self.area_to_mass_cumulative = None
        self.heaviest_length_bin = None
        self.heaviest_area_to_mass_bin = None

        # Expected fragments per length bin, saved for each (M, length cap) already seen
        self.expected_cache = {}

        # Diagnostics that the recorder module can read after each step
        self.last_step = None
        self.totals = None

    # ---------------------------------------------------------------------------------
    #                            Controller entry point
    # ---------------------------------------------------------------------------------

    def step(self, state: SimulationState) -> None:
        # Fragmentation is instantaneous, it only uses the collisions already sampled over this dt
        start_time = time.perf_counter()
        dt = state.dt

        # Get this module's own persistent random stream
        rng = state.rng(self.rng_component)

        # Build the tables the first time we see the state
        if self.area_to_mass_probabilities is None:
            self.build_area_to_mass_table(state)
        if self.totals is None:
            self.totals = self.new_tally(state)

        # Start a fresh summary
        summary = self.new_tally(state)
        summary["time"] = state.time
        summary["dt"] = dt

        # Every fragment made this step is collected here, then added to the state in one call at the end
        new_debris = np.zeros(state.debris_counts.shape, dtype=np.int64)

        # Go through every collision pair. Only reads the tally: the collision module resets it
        collisions = state.get_collisions_this_step()
        for pair in collisions:
            number_of_events = int(collisions[pair])
            if number_of_events > 0:
                self.process_collision_pair(
                    state, pair[0], pair[1], number_of_events, rng, new_debris, summary
                )

        # Add all the new debris of this step to the state
        self.add_debris_to_state(state, new_debris)

        # Store the summary and add it to the running totals
        summary["fragmentation_time_s"] = time.perf_counter() - start_time
        self.last_step = summary
        self.add_tally(self.totals, summary)

    # ---------------------------------------------------------------------------------
    #                            One collision pair
    # ---------------------------------------------------------------------------------

    def process_collision_pair(
        self, state, first, second, number_of_events, rng, new_debris, summary
    ):
        """Break up every event of one collision pair (same two classes, same shell)."""

        # Both objects must be in the same shell
        shell = first[1]
        if second[1] != shell:
            raise ValueError("Colliding entities must be in the same shell.")

        # Begin: Added this to check availability before selecting tracked masses
        if self.possible_events(state, first, second, 1, False) == 0:
            summary["collisions"] += number_of_events
            summary["skipped_events"] += number_of_events
            return
        if number_of_events > 1 and (first[0] != "debris" or second[0] != "debris"):
            for event in range(number_of_events):
                self.process_collision_pair(
                    state, first, second, 1, rng, new_debris, summary
                )
            return
        # End change

        # Masses of both objects and the relative speed in this shell
        # mass_first = self.entity_mass(state, first)
        # mass_second = self.entity_mass(state, second)
        # Begin: Replaced with this to use the selected satellite ages' tracked masses
        first_age = self.entity_age(state, first, rng)
        second_age = self.entity_age(
            state, second, rng, first_age if first == second else None
        )
        mass_first = self.entity_mass(state, first, first_age)
        mass_second = self.entity_mass(state, second, second_age)
        # End change
        speed = float(state.relative_speed_m_s[shell])

        # The heavier object is the target, the lighter one is the projectile
        if mass_first >= mass_second:
            target = first
            projectile = second
            target_mass = mass_first
            projectile_mass = mass_second
            # Begin: Added this to retain the selected target and projectile ages
            target_age, projectile_age = first_age, second_age
            # End change
        else:
            target = second
            projectile = first
            target_mass = mass_second
            projectile_mass = mass_first
            # Begin: Added this to retain ages when the target order is reversed
            target_age, projectile_age = second_age, first_age
            # End change

        # Specific energy of the impact in J per kg of target. It is the same for every event of this pair
        specific_energy = 0.5 * projectile_mass * speed**2 / target_mass
        catastrophic = specific_energy >= self.catastrophic_threshold

        # Begin: Added this to refresh surviving target masses between hits
        if number_of_events > 1 and not catastrophic:
            for event in range(number_of_events):
                self.process_collision_pair(
                    state, first, second, 1, rng, new_debris, summary
                )
            return
        # End change

        # Earlier pairs this step may already have destroyed some of these objects
        events = self.possible_events(
            state, target, projectile, number_of_events, catastrophic
        )
        summary["collisions"] += number_of_events
        summary["skipped_events"] += number_of_events - events
        if events == 0:
            return

        # Count this collision type, e.g. "active-debris": [catastrophic, non-catastrophic]
        pair_type = self.pair_type(first, second)
        if pair_type not in summary["events_by_type"]:
            summary["events_by_type"][pair_type] = [0, 0]

        if catastrophic:
            # Catastrophic - both objects are fully broken up
            summary["catastrophic_events"] += events
            summary["events_by_type"][pair_type][0] += events
            # reference_mass = target_mass + projectile_mass
            # mass_budget = target_mass + projectile_mass
            # self.remove_objects(state, target, events, rng, summary)
            # self.remove_objects(state, projectile, events, rng, summary)
            # Begin: Replaced with this to budget the actual masses removed
            target_mass = (
                self.remove_objects(state, target, events, rng, summary, target_age)
                / events
            )
            projectile_mass = (
                self.remove_objects(
                    state, projectile, events, rng, summary, projectile_age
                )
                / events
            )
            reference_mass = target_mass + projectile_mass
            mass_budget = reference_mass
            # End change
            summary["mass_removed_kg"] += events * (target_mass + projectile_mass)

        else:
            # Noncatastrophic - projectile is destroyed, target cratered but survives
            summary["noncatastrophic_events"] += events
            summary["events_by_type"][pair_type][1] += events
            speed_kms = speed / 1000.0
            # Begin: Added this to use the selected projectile's actual removed mass
            projectile_mass = (
                self.remove_objects(
                    state, projectile, events, rng, summary, projectile_age
                )
                / events
            )
            # End change
            reference_mass = projectile_mass * speed_kms**2

            # The ejected fragments cannot weigh more than the two objects together
            mass_budget = min(reference_mass, target_mass + projectile_mass)

            # self.remove_objects(state, projectile, events, rng, summary)
            summary["mass_removed_kg"] += events * projectile_mass

            # The ejected mass beyond the projectile is dug out of the target (crater)
            # crater_mass = max(0.0, mass_budget - projectile_mass)
            # self.crater_target(
            #     state,
            #     target,
            #     projectile,
            #     target_mass,
            #     crater_mass,
            #     events,
            #     rng,
            #     new_debris,
            #     summary,
            # )

        # Fragments follow the power law up to 1 m, and never beyond the size of the larger parent
        parent_length = max(
            self.entity_length(state, first), self.entity_length(state, second)
        )
        power_law_cap = self.power_law_max_length
        large_fragment_cap = None
        if self.cap_length_at_parent_size:
            power_law_cap = min(power_law_cap, parent_length)
            large_fragment_cap = parent_length

        # Sample the fragment clouds of all events and add them to this shell
        fragments = self.sample_breakups(
            state,
            reference_mass,
            mass_budget,
            events,
            power_law_cap,
            large_fragment_cap,
            rng,
            summary,
        )
        new_debris[shell] += fragments

        # Begin: Added this to debit the actual ejecta from the selected surviving target
        fragment_mass = float((fragments * state.debris_mass_kg).sum())
        if not catastrophic:
            self.crater_target(
                state,
                target,
                projectile,
                target_mass,
                fragment_mass / events - projectile_mass,
                events,
                rng,
                new_debris,
                summary,
                target_age,
            )
        # End change

        number_of_fragments = int(fragments.sum())
        summary["fragments_added"] += number_of_fragments
        summary["fragments_per_shell"][shell] += number_of_fragments
        summary["fragments_per_length_bin"] += fragments.sum(axis=1)
        # summary["fragment_mass_added_kg"] += float(
        #     (fragments * state.debris_mass_kg).sum()
        # )
        # Begin: Replaced with this to reuse the measured ejecta mass
        summary["fragment_mass_added_kg"] += fragment_mass
        # End change

    def crater_target(
        self,
        state,
        target,
        projectile,
        target_mass,
        crater_mass,
        events,
        rng,
        new_debris,
        summary,
        # Begin: Added this to crater and transfer the same selected satellite age
        age=None,
        # End change
    ):
        """Non-catastrophic hit: the target loses crater_mass and survives."""

        # Begin: Added this to debit the surviving target's tracked mass
        if self.enforce_mass_conservation:
            masses = getattr(state, f"{target[0]}_total_mass_kg")
            index = target[1:] if target[0] == "debris" else (target[1], age)
            masses[index] -= events * crater_mass
            summary["mass_removed_kg"] += events * crater_mass
            if target[0] != "debris":
                summary["satellite_crater_mass_kg"] += events * crater_mass
        # End change

        if target[0] == "active" or target[0] == "derelict":
            # Every satellite has one fixed representative mass, so the crater mass cannot be removed from it.
            # It is recorded instead, so the mass ledger stays complete
            # summary["satellite_crater_mass_kg"] += events * crater_mass

            # A hit active satellite may be disabled and become a derelict, if the projectile is big enough
            if target[0] == "active" and self.can_disable(state, projectile):
                disabled = int(rng.binomial(events, self.disable_probability_active))
                available = int(state.get_entity_counts([target])[0])
                disabled = min(disabled, available)
                if disabled > 0:
                    # state.derelict_satelites_active(
                    #     [(target, disabled)], random_generator=rng
                    # )
                    # Begin: Replaced with this to transfer the selected target age
                    state.derelict_satelites_active(
                        [(target, disabled)], ages=[age], random_generator=rng
                    )
                    # End change
                    summary["disabled_satellites"] += disabled
            return

        # Debris target: its remnant (target mass - crater mass) may fit a lighter cell of the same area-to-mass column.
        # Pick between the two cells around the remnant mass so that the average mass is exactly right
        # remnant_mass = target_mass - crater_mass
        # if crater_mass <= 0.0:
        #     return

        # shell = target[1]
        # length_bin = target[2]
        # area_to_mass_bin = target[3]
        # column = state.debris_mass_kg[:, area_to_mass_bin]

        # Smallest length bin whose fragments are at least as heavy as the remnant
        # upper_bin = 0
        # while upper_bin < length_bin and column[upper_bin] < remnant_mass:
        #     upper_bin += 1

        # if upper_bin == 0:
        # Remnant lighter than the lightest cell: keep it there with probability remnant / cell mass
        #     probability_upper = remnant_mass / column[0]
        # else:
        #     lower_mass = column[upper_bin - 1]
        #     probability_upper = (remnant_mass - lower_mass) / (
        #         column[upper_bin] - lower_mass
        #     )
        # probability_upper = min(1.0, max(0.0, probability_upper))

        # to_upper = int(rng.binomial(events, probability_upper))
        # to_lower = events - to_upper
        # if upper_bin == 0:
        # No lighter cell exists, these remnants are too small to track
        #     to_lower_bin = None
        # else:
        #     to_lower_bin = upper_bin - 1

        # Targets that stay in their own cell do not need to move
        # if upper_bin == length_bin:
        #     moved = to_lower
        # else:
        #     moved = events

        # if moved > 0:
        #     state.remove_entities([(target, moved)])
        #     summary["mass_removed_kg"] += moved * target_mass
        #     if upper_bin != length_bin and to_upper > 0:
        #         new_debris[shell, upper_bin, area_to_mass_bin] += to_upper
        #         summary["remnant_mass_added_kg"] += to_upper * column[upper_bin]
        #     if to_lower_bin is not None and to_lower > 0:
        #         new_debris[shell, to_lower_bin, area_to_mass_bin] += to_lower
        #         summary["remnant_mass_added_kg"] += to_lower * column[to_lower_bin]

    # ---------------------------------------------------------------------------------
    #                NASA Standard Breakup Model: fragment numbers
    # ---------------------------------------------------------------------------------

    def cumulative_fragment_number(self, reference_mass, length):
        """N(>= L_c) = 0.1 M^(0.75) L_c^(-1.71) (M in kg, L_c in m)"""

        return (
            self.fragment_coefficient
            * (reference_mass**self.mass_exponent)
            * (length**self.length_exponent)
        )

    def expected_fragments_per_length_bin(
        self, length_edges, reference_mass, largest_length=None
    ):
        """Expected number of fragments between each pair of length edges

        Bin i holds N(>= L_i) - N(>= L_(i+1)). If largest_length is given, no fragment can be longer than it, so the upper edge is cut at that length."""

        length_bins = len(length_edges) - 1
        expected = np.zeros(length_bins)

        for length_bin in range(length_bins):
            lower = float(length_edges[length_bin])
            upper = float(length_edges[length_bin + 1])

            # Cut the bin at the largest allowed fragment size
            if largest_length is not None and upper > largest_length:
                upper = largest_length

            # Bins that start above the cut get nothing
            if upper <= lower:
                continue

            expected[length_bin] = self.cumulative_fragment_number(
                reference_mass, lower
            ) - self.cumulative_fragment_number(reference_mass, upper)

        return expected

    def cached_expected_fragments(self, state, reference_mass, largest_length):
        """Same as expected_fragments_per_length_bin, but each (M, cap) is only calculated once."""

        key = (reference_mass, largest_length)
        if key not in self.expected_cache:
            # Keep the memory use bounded on very long runs
            if len(self.expected_cache) > 100000:
                self.expected_cache = {}
            self.expected_cache[key] = self.expected_fragments_per_length_bin(
                state.length_edges_m, reference_mass, largest_length
            )
        return self.expected_cache[key]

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
        """Sample `events` identical breakups. Returns the summed fragment counts with shape [L, Q]."""

        expected = self.cached_expected_fragments(state, reference_mass, power_law_cap)
        length_bins = len(state.length_edges_m) - 1
        area_to_mass_bins = len(state.area_to_mass_edges_m2_per_kg) - 1
        total = np.zeros((length_bins, area_to_mass_bins), dtype=np.int64)

        # Sample the events in chunks so the [events, L, Q] array never gets too big
        done = 0
        while done < events:
            chunk = min(self.event_chunk_size, events - done)

            # Step 1 and 2 - power law fragments of every event in this chunk, shape [chunk, L, Q]
            clouds = self.sample_power_law_clouds(expected, chunk, rng)

            # Step 3 - mass conservation, event by event
            if self.enforce_mass_conservation:
                self.conserve_mass(
                    state, clouds, mass_budget, large_fragment_cap, rng, summary
                )

            # Largest single breakup so far (number of fragments)
            biggest = int(clouds.sum(axis=(1, 2)).max())
            if biggest > summary["largest_breakup_fragments"]:
                summary["largest_breakup_fragments"] = biggest

            total += clouds.sum(axis=0)
            done += chunk

        return total

    def sample_power_law_clouds(self, expected, chunk, rng):
        """Fragment counts for `chunk` breakups at once, shape [chunk, L, Q]."""

        length_bins = len(expected)
        area_to_mass_bins = self.area_to_mass_probabilities.shape[1]
        total_expected = expected.sum()
        if total_expected <= 0.0:
            return np.zeros((chunk, length_bins, area_to_mass_bins), dtype=np.int64)

        # Step 1 - Number of fragments in each length bin, shape [chunk, L]
        if self.fragment_count_sampling == "poisson":
            # Independent Poisson number in every length bin
            per_length_bin = rng.poisson(expected, size=(chunk, length_bins))
        else:
            # The SBM gives one total number. Round it stochastically so the average stays exactly N, then share it out between the bins
            whole_part = math.floor(total_expected)
            fraction = total_expected - whole_part
            totals = whole_part + (rng.random(chunk) < fraction)
            per_length_bin = rng.multinomial(totals, expected / total_expected)

        # Step 2 - Split each length bin into area-to-mass bins, shape [chunk, L, Q]
        if self.clip_area_to_mass_to_edges:
            # Rows already sum to one
            return rng.multinomial(per_length_bin, self.area_to_mass_probabilities)

        # Add an extra "outside the edges" category, then throw it away
        outside = 1.0 - self.area_to_mass_probabilities.sum(axis=1)
        outside = np.clip(outside, 0.0, None)
        extended = np.column_stack((self.area_to_mass_probabilities, outside))
        extended = extended / extended.sum(axis=1)[:, None]
        drawn = rng.multinomial(per_length_bin, extended)
        return drawn[:, :, :-1]

    def generate_fragment_length(self, m1, m2, L_c_min, L_c_max, rng):
        """Draw individual fragment lengths for one catastrophic breakup.
        This does not use the histogram, it is meant for verifying the power law: N = 0.1 (m1+m2)^(0.75) [L_min^(-1.71) - L_max^(-1.71)]."""

        reference_mass = m1 + m2
        expected = self.cumulative_fragment_number(
            reference_mass, L_c_min
        ) - self.cumulative_fragment_number(reference_mass, L_c_max)

        # Stochastic rounding of the number of fragments
        total = math.floor(expected)
        if rng.random() < expected - total:
            total += 1

        # Inverse CDF of P(> L) = (L^-b - Lmax^-b) / (Lmin^-b - Lmax^-b), b = 1.71
        b = -self.length_exponent
        uniform = rng.random(total)
        low_term = L_c_min ** (-b)
        high_term = L_c_max ** (-b)
        lengths = (low_term - uniform * (low_term - high_term)) ** (-1.0 / b)
        return lengths

    # ---------------------------------------------------------------------------------
    #              NASA Standard Breakup Model: area-to-mass distribution
    # ---------------------------------------------------------------------------------

    def build_area_to_mass_table(self, state):
        """Build the [L, Q] table of P(area-to-mass bin | length bin)."""
        length_edges = np.asarray(state.length_edges_m, dtype=float)
        area_to_mass_edges = np.asarray(state.area_to_mass_edges_m2_per_kg, dtype=float)

        # The power law diverges at L = 0, so the smallest length edge must be positive
        if length_edges[0] <= 0.0:
            raise ValueError(
                "The smallest length edge must be positive for the power law."
            )
        if np.any(np.diff(length_edges) <= 0.0):
            raise ValueError("Length edges must be increasing.")
        if np.any(np.diff(area_to_mass_edges) <= 0.0):
            raise ValueError("Area-to-mass edges must be increasing.")

        length_bins = len(length_edges) - 1
        area_to_mass_bins = len(area_to_mass_edges) - 1
        table = np.zeros((length_bins, area_to_mass_bins))

        for length_bin in range(length_bins):
            # Split the length bin into smaller pieces, evenly spaced in log(L)
            sub_edges = np.geomspace(
                length_edges[length_bin],
                length_edges[length_bin + 1],
                self.area_to_mass_substeps + 1,
            )

            row = np.zeros(area_to_mass_bins)
            total_weight = 0.0

            for piece in range(self.area_to_mass_substeps):
                lower = sub_edges[piece]
                upper = sub_edges[piece + 1]

                # Weight each piece by how many fragments it holds (M cancels out)
                weight = self.cumulative_fragment_number(
                    1.0, lower
                ) - self.cumulative_fragment_number(1.0, upper)

                # Representative length of the piece: geometric centre
                length = math.sqrt(lower * upper)
                probabilities = self.area_to_mass_bin_probabilities(
                    length, area_to_mass_edges
                )

                row += weight * probabilities
                total_weight += weight

            table[length_bin] = row / total_weight

        self.area_to_mass_probabilities = table

        # Cumulative sum of each row, used to draw one area-to-mass bin quickly
        self.area_to_mass_cumulative = np.cumsum(table, axis=1)

        # Histogram cells sorted from the heaviest to the lightest fragment (masses never change)
        order = np.argsort(state.debris_mass_kg, axis=None)[::-1]
        self.heaviest_length_bin, self.heaviest_area_to_mass_bin = np.unravel_index(
            order, state.debris_mass_kg.shape
        )

    def area_to_mass_bin_probabilities(self, length, area_to_mass_edges):
        """Probability of each area-to-mass bin for fragments of a given length."""
        # Cumulative probability at each edge, in chi = log10(A/M)
        cdf = np.zeros(len(area_to_mass_edges))
        for index in range(len(area_to_mass_edges)):
            edge = area_to_mass_edges[index]
            if edge <= 0.0:
                # log10(0) = -infinity, so nothing lies below this edge
                cdf[index] = 0.0
            else:
                cdf[index] = self.area_to_mass_cdf(length, math.log10(edge))

        # Probability inside each bin
        probabilities = np.diff(cdf)

        # Put the tails into the end bins if requested
        if self.clip_area_to_mass_to_edges:
            probabilities[0] += cdf[0]
            probabilities[-1] += 1.0 - cdf[-1]

        # Guard against tiny negative values from rounding
        probabilities = np.clip(probabilities, 0.0, None)
        return probabilities

    def area_to_mass_cdf(self, length, chi):
        """CDF of chi = log10(A/M) for spacecraft fragments of length L (m).

        L >= 11 cm: two-Gaussian distribution for large fragments.
        L <=  8 cm: one-Gaussian distribution for small fragments.
        In between: linear blend of the two ("bridging" region of the SBM).
        """
        lam = math.log10(length)

        large_cdf = self.large_fragment_cdf(lam, chi)
        small_cdf = self.small_fragment_cdf(lam, chi)

        if length >= 0.11:
            return large_cdf
        if length <= 0.08:
            return small_cdf

        # Bridging region: weight goes from 0 at 8 cm to 1 at 11 cm
        weight = (length - 0.08) / (0.11 - 0.08)
        return weight * large_cdf + (1.0 - weight) * small_cdf

    def large_fragment_cdf(self, lam, chi):
        """Spacecraft fragments with L > 11 cm (Johnson et al. 2001)."""
        # Mixing fraction alpha
        if lam <= -1.95:
            alpha = 0.0
        elif lam < 0.55:
            alpha = 0.3 + 0.4 * (lam + 1.2)
        else:
            alpha = 1.0

        # First Gaussian: mean and width
        if lam <= -1.1:
            mu_1 = -0.6
        elif lam < 0.0:
            mu_1 = -0.6 - 0.318 * (lam + 1.1)
        else:
            mu_1 = -0.95

        if lam <= -1.3:
            sigma_1 = 0.1
        elif lam < -0.3:
            sigma_1 = 0.1 + 0.2 * (lam + 1.3)
        else:
            sigma_1 = 0.3

        # Second Gaussian: mean and width
        if lam <= -0.7:
            mu_2 = -1.2
        elif lam < -0.1:
            mu_2 = -1.2 - 1.333 * (lam + 0.7)
        else:
            mu_2 = -2.0

        if lam <= -0.5:
            sigma_2 = 0.5
        elif lam < -0.3:
            sigma_2 = 0.5 - (lam + 0.5)
        else:
            sigma_2 = 0.3

        first = self.normal_cdf(chi, mu_1, sigma_1)
        second = self.normal_cdf(chi, mu_2, sigma_2)
        return alpha * first + (1.0 - alpha) * second

    def small_fragment_cdf(self, lam, chi):
        """Fragments with L < 8 cm (Johnson et al. 2001)."""
        if lam <= -1.75:
            mu = -0.3
        elif lam < -1.25:
            mu = -0.3 - 1.4 * (lam + 1.75)
        else:
            mu = -1.0

        if lam <= -3.5:
            sigma = 0.2
        else:
            sigma = 0.2 + 0.1333 * (lam + 3.5)

        return self.normal_cdf(chi, mu, sigma)

    def normal_cdf(self, x, mean, sigma):
        z = (x - mean) / (sigma * math.sqrt(2.0))
        return 0.5 * (1.0 + math.erf(z))

    # ---------------------------------------------------------------------------------
    #                      Mass conservation (Krisko 2011)
    # ---------------------------------------------------------------------------------

    def conserve_mass(
        self, state, clouds, mass_budget, large_fragment_cap, rng, summary
    ):
        """Make every fragment cloud in `clouds` weigh mass_budget on average. Changes clouds in place."""

        masses = state.debris_mass_kg

        # Mass of every cloud at once, shape [chunk]
        cloud_masses = (clouds * masses).sum(axis=(1, 2))

        for event in range(len(clouds)):
            cloud = clouds[event]
            cloud_mass = cloud_masses[event]

            # Too heavy: remove the heaviest fragments until the cloud fits
            if cloud_mass > mass_budget:
                removed_count, removed_mass = self.enforce_mass_budget(
                    state, cloud, mass_budget
                )
                summary["fragments_removed_for_mass"] += removed_count
                cloud_mass -= removed_mass

            # Too light: the missing mass becomes a few large fragments
            missing_mass = mass_budget - cloud_mass
            if missing_mass > 0.0:
                self.deposit_missing_mass(
                    state, cloud, missing_mass, large_fragment_cap, rng, summary
                )

    def enforce_mass_budget(self, state, fragments, mass_budget):
        """Remove the heaviest fragments until the cloud fits in the mass budget.

        Changes fragments in place. Returns (number removed, mass removed in kg).
        Same rule as removing cell by cell from the heaviest fragment down, but done with a
        cumulative sum instead of a Python loop over every cell.
        """
        masses = state.debris_mass_kg
        total_mass = float((fragments * masses).sum())
        if total_mass <= mass_budget:
            return 0, 0.0

        excess = total_mass - mass_budget

        # Cells sorted from the heaviest to the lightest fragment
        length_bins = self.heaviest_length_bin
        area_to_mass_bins = self.heaviest_area_to_mass_bin
        counts = fragments[length_bins, area_to_mass_bins]
        cell_masses = masses[length_bins, area_to_mass_bins]

        # Mass removed if we empty the cells one after the other, heaviest first
        cumulative_mass = np.cumsum(counts * cell_masses)

        # First cell where the removed mass reaches the excess
        last = int(np.searchsorted(cumulative_mass, excess))
        last = min(last, len(counts) - 1)

        # Every heavier cell is emptied completely
        removed_count = int(counts[:last].sum())
        removed_mass = float(cumulative_mass[last - 1]) if last > 0 else 0.0
        fragments[length_bins[:last], area_to_mass_bins[:last]] = 0

        # In the last cell, remove just enough fragments to clear what is left of the excess
        left = excess - removed_mass
        if left > 0.0:
            number = min(int(counts[last]), math.ceil(left / cell_masses[last]))
            fragments[length_bins[last], area_to_mass_bins[last]] -= number
            removed_count += number
            removed_mass += number * float(cell_masses[last])

        return removed_count, removed_mass

    def deposit_missing_mass(
        self, state, cloud, missing_mass, large_fragment_cap, rng, summary
    ):
        """Put missing_mass into the cloud as the largest fragments that fit (Krisko 2011).

        Uses the largest allowed length bin whose fragment is not heavier than the missing mass.
        The number of fragments is rounded stochastically, so the average mass added is exactly
        missing_mass. Changes cloud in place."""

        length_edges = state.length_edges_m
        masses = state.debris_mass_kg
        area_to_mass_bin_count = masses.shape[1]

        # Largest length bin a fragment can be in: it cannot be bigger than its parent
        top_bin = len(length_edges) - 2
        if large_fragment_cap is not None:
            while top_bin > 0 and length_edges[top_bin] >= large_fragment_cap:
                top_bin -= 1

        # Draw one area-to-mass bin for every allowed length bin at once (SBM distribution of each length bin)
        length_bins = np.arange(top_bin + 1)
        cumulative = self.area_to_mass_cumulative[length_bins]
        uniform = rng.random(top_bin + 1) * cumulative[:, -1]
        area_to_mass_bins = (cumulative <= uniform[:, None]).sum(axis=1)
        area_to_mass_bins = np.minimum(area_to_mass_bins, area_to_mass_bin_count - 1)
        fragment_masses = masses[length_bins, area_to_mass_bins]

        # Largest length bin whose fragment is not heavier than the missing mass (or the smallest bin if none fit)
        fits = np.nonzero(fragment_masses <= missing_mass)[0]
        if len(fits) > 0:
            length_bin = int(fits[-1])
        else:
            length_bin = 0
        area_to_mass_bin = int(area_to_mass_bins[length_bin])
        fragment_mass = fragment_masses[length_bin]

        # Number of fragments, rounded stochastically so the average mass added is exactly missing_mass
        expected_number = missing_mass / fragment_mass
        number = math.floor(expected_number)
        if rng.random() < expected_number - number:
            number += 1
        cloud[length_bin, area_to_mass_bin] += number
        summary["large_fragments_added"] += number

    # ---------------------------------------------------------------------------------
    #                                  Small helpers
    # ---------------------------------------------------------------------------------

    def possible_events(
        self, state, target, projectile, number_of_events, catastrophic
    ):
        """How many of the sampled events can happen with the objects that are still available."""

        counts = state.get_entity_counts([target, projectile])
        target_count = int(counts[0])
        projectile_count = int(counts[1])

        if target == projectile:
            # Both objects come from the same class
            if catastrophic:
                possible = target_count // 2
            else:
                possible = target_count - 1
        else:
            if catastrophic:
                possible = min(target_count, projectile_count)
            elif target_count >= 1:
                possible = projectile_count
            else:
                possible = 0

        return max(0, min(number_of_events, possible))

    def can_disable(self, state, projectile):
        """True if the projectile is at least disable_min_projectile_length_m long."""
        if self.disable_min_projectile_length <= 0.0:
            return True
        if projectile[0] == "debris":
            # Smallest length the projectile can have: the lower edge of its length bin
            smallest_length = float(state.length_edges_m[projectile[2]])
        else:
            smallest_length = self.entity_length(state, projectile)
        return smallest_length >= self.disable_min_projectile_length

    # def remove_objects(self, state, entity, number, rng, summary):
    # Begin: Replaced with this to remove the selected age and return its actual mass
    def remove_objects(self, state, entity, number, rng, summary, age=None):
        if number <= 0:
            # return
            return 0.0
        if entity[0] == "debris":
            # state.remove_entities([(entity, number)])
            removed_mass = state.remove_entities([(entity, number)])[0]
        else:
            # state.remove_satelites([(entity, number)], random_generator=rng)
            removed_mass = state.remove_satelites(
                [(entity, number)], ages=[age], random_generator=rng
            )[0]
        summary["destroyed_" + entity[0]] += number
        return float(removed_mass)

    # End change

    def add_debris_to_state(self, state, new_debris):
        """Add the [S, L, Q] array of new debris to the state in one call."""
        additions = []
        for index in np.argwhere(new_debris > 0):
            shell = int(index[0])
            length_bin = int(index[1])
            area_to_mass_bin = int(index[2])
            entity = ("debris", shell, length_bin, area_to_mass_bin)
            additions.append(
                (entity, int(new_debris[shell, length_bin, area_to_mass_bin]))
            )
        if len(additions) > 0:
            state.add_entities(additions)

    def pair_type(self, first, second):
        names = [first[0], second[0]]
        names.sort(key=Population_Order.get)
        return names[0] + "-" + names[1]

    # def entity_mass(self, state, entity):
    #     population = entity[0]
    #     if population == "active" or population == "derelict":
    #         return float(state.satellite_properties[population]["mass_kg"])
    #     if population == "debris":
    #         return float(state.debris_mass_kg[entity[2], entity[3]])
    #     raise ValueError("Unknown population type.")
    # Begin: Replaced with this to read tracked cell or selected-age mean masses
    def entity_mass(self, state, entity, age=None):
        if age is None:
            return float(state.get_entity_mean_mass_kg([entity])[0])
        masses = getattr(state, f"{entity[0]}_total_mass_kg")
        counts = state.get_satellite_age_counts(entity[0], entity[1])
        return float(masses[entity[1], age] / counts[age])

    # End change

    # Begin: Added this to select satellite ages once without replacement
    def entity_age(self, state, entity, rng, excluded_age=None):
        if entity[0] == "debris":
            return None
        counts = state.get_satellite_age_counts(entity[0], entity[1])
        if excluded_age is not None:
            counts = counts.copy()
            counts[excluded_age] -= 1
        return int(np.argmax(rng.multivariate_hypergeometric(counts, 1)))

    # End change

    def entity_length(self, state, entity):
        """Characteristic size of an object, used to cap fragment lengths."""
        population = entity[0]
        if population == "active" or population == "derelict":
            return 2.0 * float(
                state.satellite_properties[population]["collision_radius_m"]
            )
        if population == "debris":
            # Upper edge of the debris object's own length bin
            return float(state.length_edges_m[entity[2] + 1])
        raise ValueError("Unknown population type.")

    # ---------------------------------------------------------------------------------
    #                            Tallies and final summary
    # ---------------------------------------------------------------------------------

    def new_tally(self, state):
        """Empty set of counters for one step (or for the whole run)."""
        shell_count = state.debris_counts.shape[0]
        length_bins = state.debris_counts.shape[1]
        return {
            "collisions": 0,
            "catastrophic_events": 0,
            "noncatastrophic_events": 0,
            "skipped_events": 0,
            "disabled_satellites": 0,
            "destroyed_active": 0,
            "destroyed_derelict": 0,
            "destroyed_debris": 0,
            "fragments_added": 0,
            "fragments_per_shell": np.zeros(shell_count, dtype=np.int64),
            "fragments_per_length_bin": np.zeros(length_bins, dtype=np.int64),
            "fragments_removed_for_mass": 0,
            "large_fragments_added": 0,
            "largest_breakup_fragments": 0,
            "events_by_type": {},
            "mass_removed_kg": 0.0,
            "fragment_mass_added_kg": 0.0,
            "remnant_mass_added_kg": 0.0,
            "satellite_crater_mass_kg": 0.0,
            "fragmentation_time_s": 0.0,
        }

    def add_tally(self, totals, step_tally):
        """Add one step's counters to the running totals."""
        for key in totals:
            if key == "largest_breakup_fragments":
                totals[key] = max(totals[key], step_tally[key])
            elif key == "events_by_type":
                for pair_type in step_tally[key]:
                    if pair_type not in totals[key]:
                        totals[key][pair_type] = [0, 0]
                    totals[key][pair_type][0] += step_tally[key][pair_type][0]
                    totals[key][pair_type][1] += step_tally[key][pair_type][1]
            else:
                totals[key] = totals[key] + step_tally[key]

    def print_summary(self, state=None, run_time_s=None):
        """Print a table of everything fragmentation did over the whole run."""

        totals = self.totals
        if totals is None:
            print("Fragmentation: no steps were run.")
            return

        line = "-" * 62

        def row(label, value):
            print(f"  {label:<42}{value:>18}")

        print()
        print("=" * 62)
        print("              FRAGMENTATION SUMMARY (whole run)")
        print("=" * 62)

        # Collisions
        print("Collisions")
        print(line)
        row("Collisions received", f"{totals['collisions']:,}")
        row("  Catastrophic", f"{totals['catastrophic_events']:,}")
        row("  Non-catastrophic", f"{totals['noncatastrophic_events']:,}")
        row("  Skipped (objects already gone)", f"{totals['skipped_events']:,}")
        for pair_type in sorted(totals["events_by_type"]):
            counts = totals["events_by_type"][pair_type]
            row(f"  {pair_type} (cat. / non-cat.)", f"{counts[0]:,} / {counts[1]:,}")

        # Objects
        print("Objects")
        print(line)
        row("Active satellites destroyed", f"{totals['destroyed_active']:,}")
        row("Derelict satellites destroyed", f"{totals['destroyed_derelict']:,}")
        row("Debris destroyed", f"{totals['destroyed_debris']:,}")
        row(
            "Active satellites disabled (-> derelict)",
            f"{totals['disabled_satellites']:,}",
        )

        # Fragments
        print("Fragments created")
        print(line)
        row("Total fragments", f"{totals['fragments_added']:,}")
        if state is not None:
            per_bin = totals["fragments_per_length_bin"]
            centres = np.sqrt(state.length_edges_m[:-1] * state.length_edges_m[1:])
            row("  >= 10 cm", f"{int(per_bin[centres >= 0.1].sum()):,}")
            row(
                "  1 cm - 10 cm",
                f"{int(per_bin[(centres >= 0.01) & (centres < 0.1)].sum()):,}",
            )
            row("  < 1 cm", f"{int(per_bin[centres < 0.01].sum()):,}")
        row(
            "Largest single breakup (fragments)",
            f"{totals['largest_breakup_fragments']:,}",
        )
        row("Large fragments added for mass", f"{totals['large_fragments_added']:,}")
        row(
            "Heaviest fragments removed for mass",
            f"{totals['fragments_removed_for_mass']:,}",
        )

        # Mass ledger: what left the populations, and where it went
        mass_in = totals["mass_removed_kg"]
        # mass_out = (
        #     totals["fragment_mass_added_kg"]
        #     + totals["remnant_mass_added_kg"]
        #     - totals["satellite_crater_mass_kg"]
        # )
        # Begin: Replaced with this to include crater debits in the actual mass removed
        mass_out = totals["fragment_mass_added_kg"] + totals["remnant_mass_added_kg"]
        # End change
        residual = mass_out - mass_in
        print("Mass ledger")
        print(line)
        # row("Mass of destroyed / moved objects", f"{mass_in:,.1f} kg")
        # Begin: Replaced with this to include mass debited from surviving targets
        row("Mass removed from populations", f"{mass_in:,.1f} kg")
        # End change
        row("Mass of new fragments", f"{totals['fragment_mass_added_kg']:,.1f} kg")
        row(
            "Mass of cratered debris remnants",
            f"{totals['remnant_mass_added_kg']:,.1f} kg",
        )
        row(
            # "Crater mass from fixed-mass satellites",
            # Begin: Replaced with this to describe the tracked satellite mass debit
            "Crater mass from surviving satellites",
            # End change
            f"{totals['satellite_crater_mass_kg']:,.1f} kg",
        )
        if mass_in > 0.0:
            row(
                "Mass residual (should be ~0)",
                f"{residual:+,.1f} kg ({100 * residual / mass_in:+.2f}%)",
            )
        else:
            row("Mass residual (should be ~0)", f"{residual:+,.1f} kg")

        # Final populations
        if state is not None:
            print("Final populations")
            print(line)
            row("Active satellites", f"{int(state.active_counts.sum()):,}")
            row("Derelict satellites", f"{int(state.derelict_counts.sum()):,}")
            row("Debris objects", f"{int(state.debris_counts.sum()):,}")

        # Time
        print("Time")
        print(line)
        row("Time spent in fragmentation", f"{totals['fragmentation_time_s']:,.1f} s")
        if run_time_s is not None:
            row("Total run time", f"{run_time_s:,.1f} s")
        print("=" * 62)
        print()

    # ---------------------------------------------------------------------------------
    #                                  Config loading
    # ---------------------------------------------------------------------------------

    def load_settings(self, module_config):
        """Accept a dict, a module/object with attributes, or a path to a .py file."""
        settings = dict(Default_Config)

        if module_config is None:
            return settings

        # A path to a config file: run it and read its global variables.
        # Its globals also hold imports, so no typo warnings in that case.
        loaded_from_file = False
        if isinstance(module_config, (str, Path)):
            module_config = run_path(str(module_config))
            loaded_from_file = True

        for key in Default_Config:
            if isinstance(module_config, dict):
                if key in module_config:
                    settings[key] = module_config[key]
            else:
                if hasattr(module_config, key):
                    settings[key] = getattr(module_config, key)

        # Warn about likely typos in a dict config
        if isinstance(module_config, dict) and not loaded_from_file:
            for key in module_config:
                if key not in Default_Config and not key.startswith("_"):
                    warnings.warn(
                        f"Unknown fragmentation setting ignored: {key}", RuntimeWarning
                    )

        return settings
