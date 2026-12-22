"""
File name: fragmentation.py
Written by: Sabrina Buonamici #40287448
Description:

Fragmentation module template following the shared simulation contract.

Implements the NASA Standard Breakup Model for collisions sampled by the collision module.

Collisions are sampled by the collision module, which also owns and resets
state.collisions_this_step every step. This module reads that tally and
breaks up the objects involved.

For every collision stored in state.collisions_this_step, the following code:
    1. Looks up the two object's masses and the shell's relative speed.
    2. Decides if the collision is catastrophic using the specific energy:
        E* = (1/2) m_p v^2 / m_t -> compared to 40 J/g.
    3. Picks the reference mass M of the breakup:
        catastrophic: M = m_t + m_p (kg)
        non-catastrophic: M = m_p * (v in km/s)^2 (kg)
    4. Samples the number of fragments in each length bin from
        N(>= L_c) = 0.1 * M^0.75 * L_c^(-1.71)
    5. Splits each length bin into area-to-mass bins using the NASA SBM area-to-mass distribution for
       spacecraft fragments.
    6. Removes destroyed objects, turns hit active satellites into derelicts (non-catastrophic case),
       and adds the new fragments to the debris histogram.

    Fragments are placed in the shell where the collision happened. Atmospheric decay (Eshaal's module) is responsible for moving them afterwards.
"""

import math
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
    # How the number of fragments per breakup is chosen:
    # "fixed" => the SBM number N, rounded stochastically (mean is exact)
    # "poisson" => an independent Poisson draw in each length bin
    "fragment_count_sampling": "fixed",
    # Probability that a non-catastrophic hit disables an active satellite
    # (turns it into a derelict). 1.0 means every lethal hit disables it.
    "disable_probability_active": 1.0,
    # If True, fragments:
    # 1. Cannot be longer than the larger parent object
    # 2. Must never exceed the available mass of the system
    # 3. Fragments with area-to-mass outside the histogram edges are put in the first / last bin.
    #    If False, they are untracked
    "cap_length_at_parent_size": True,
    "enforce_mass_conservation": True,
    "clip_area_to_mass_to_edges": True,
    # Number of sub-intervals used inside each length bin when averaging the area-to-mass distribution (depends on L)
    "area_to_mass_substeps": 5,
}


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
        self.fragment_count_sampling = self.settings["fragment_count_sampling"]
        self.disable_probability_active = float(
            self.settings["disable_probability_active"]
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

        # The [L, Q] area-to-mass probability table depends only on the histogram edges stored in the state, so it is built once, on the first step
        self.area_to_mass_probabilities = None
        # Begin: Added this to cache reusable length distributions
        self.length_distributions = {}
        # End change

        # Diagnostics that the recorder module can read after each step
        self.last_step = None
        self.totals = {
            "catastrophic_events": 0,
            "noncatastrophic_events": 0,
            "skipped_events": 0,
            "disabled_satellites": 0,
            "fragments_added": 0,
            "fragments_removed_for_mass": 0,
            "mass_removed_kg": 0.0,
        }

    # ---------------------------------------------------------------------------------
    #                            Controller entry point
    # ---------------------------------------------------------------------------------

    def step(self, state: SimulationState) -> None:
        # Fragmentation is instantaneous, it only uses the collisions already sampled over this dt
        dt = state.dt

        # Get this module's own persistent random stream
        rng = state.rng(self.rng_component)

        # Build the area-to-mass table the first time we see the state
        if self.area_to_mass_probabilities is None:
            self.build_area_to_mass_table(state)

        # Start a fresh summary
        shell_count = state.debris_counts.shape[0]
        summary = {
            "time": state.time,
            "dt": dt,
            "catastrophic_events": 0,
            "noncatastrophic_events": 0,
            "skipped_events": 0,
            "disabled_satellites": 0,
            "fragments_added_per_shell": np.zeros(shell_count, dtype=int),
            "fragments_removed_for_mass": 0,
            "mass_removed_kg": 0.0,
        }

        # Go through every collision pair and every event of that pair. Only reads the tally: the collision module resets it
        collisions = state.get_collisions_this_step()
        for pair in collisions:
            first = pair[0]
            second = pair[1]
            number_of_events = int(collisions[pair])

            for event in range(number_of_events):
                self.process_one_collision(state, first, second, rng, summary)

        # Store the summary and add it to the running totals
        self.last_step = summary
        self.totals["catastrophic_events"] += summary["catastrophic_events"]
        self.totals["noncatastrophic_events"] += summary["noncatastrophic_events"]
        self.totals["skipped_events"] += summary["skipped_events"]
        self.totals["disabled_satellites"] += summary["disabled_satellites"]
        self.totals["fragments_added"] += int(
            summary["fragments_added_per_shell"].sum()
        )
        self.totals["fragments_removed_for_mass"] += summary[
            "fragments_removed_for_mass"
        ]
        self.totals["mass_removed_kg"] += summary["mass_removed_kg"]

    # ---------------------------------------------------------------------------------
    #                            One collision event
    # ---------------------------------------------------------------------------------

    def process_one_collision(self, state, first, second, rng, summary):

        # Both objects must be in the same shell
        shell = first[1]
        if second[1] != shell:
            raise ValueError("Colliding entities must be in the same shell.")

        # Earlier events this step may already have destroyed these objects
        if not self.participants_available(state, first, second):
            summary["skipped_events"] += 1
            return

        # Masses of both objects and the relative speed in this shell
        # mass_first = self.entity_mass(state, first)
        # mass_second = self.entity_mass(state, second)
        # Begin: Replaced with this to use the selected objects' tracked masses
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

        # Specific energy of the impact in J per kg of target
        specific_energy = 0.5 * projectile_mass * speed**2 / target_mass

        # Largest fragment allowed: the size of the larger of the two objects
        largest_length = max(
            self.entity_length(state, first), self.entity_length(state, second)
        )

        if specific_energy >= self.catastrophic_threshold:
            # Catastrophic - both objects are fully broken up
            summary["catastrophic_events"] += 1
            # reference_mass = target_mass + projectile_mass
            # mass_budget = target_mass + projectile_mass
            # self.remove_one(state, target, rng)
            # self.remove_one(state, projectile, rng)
            # Begin: Replaced with this to budget the actual masses removed
            target_mass = self.remove_one(state, target, rng, target_age)
            projectile_mass = self.remove_one(state, projectile, rng, projectile_age)
            reference_mass = target_mass + projectile_mass
            mass_budget = reference_mass
            # End change

        else:
            # Noncatastrophic - projectile is destroyed, target cratered but survives
            summary["noncatastrophic_events"] += 1
            speed_kms = speed / 1000.0
            # reference_mass = projectile_mass * speed_kms**2

            # The ejected object cannot weigh more than the two objects together
            # mass_budget = min(reference_mass, target_mass + projectile_mass)
            # self.remove_one(state, projectile, rng)
            # Begin: Replaced with this to use the selected projectile's removed mass
            projectile_mass = self.remove_one(state, projectile, rng, projectile_age)
            reference_mass = projectile_mass * speed_kms**2
            mass_budget = min(reference_mass, target_mass + projectile_mass)
            # End change

            # A hit active satellite may be disabled and become a derelict
            disabled = rng.random() < self.disable_probability_active
            if target[0] == "active" and disabled:
                # state.derelict_satelites_active([(target, 1)], random_generator=rng)
                # Begin: Replaced with this to transfer the same selected target
                state.derelict_satelites_active(
                    [(target, 1)], ages=[target_age], random_generator=rng
                )
                target = ("derelict", shell, 0, 0)
                # End change
                summary["disabled_satellites"] += 1

        # Sample the fragment cloud as a [L, Q] histogram
        if not self.cap_length_at_parent_size:
            largest_length = None

        # fragments = self.sample_fragment_histogram(
        # state, reference_mass, largest_length, rng

        # Begin: Replaced with this to apply the mass budget during sampling
        fragments, correction, removed_count, removed_mass = (
            self.sample_fragment_histogram(
                state,
                reference_mass,
                largest_length,
                rng,
                mass_budget=mass_budget if self.enforce_mass_conservation else None,
            )
            # End change
        )

        # Removes the heaviest fragments if the cloud weighs more than allowed
        # if self.enforce_mass_conservation:
        # removed_count, removed_mass = self.enforce_mass_budget(
        # state, fragments, mass_budget
        # )
        # summary["fragments_removed_for_mass"] += removed_count
        # summary["mass_removed_kg"] += removed_mass

        # Begin: Replaced with this to record skipped fragments and rejected mass
        summary["fragments_removed_for_mass"] += removed_count
        summary["mass_removed_kg"] += removed_mass
        # End change

        # Add the fragments to the debris population of this shell
        additions = []
        length_bins = fragments.shape[0]
        area_to_mass_bins = fragments.shape[1]

        # Begin: Added this to prepare per-cell masses and the terminal correction
        total_masses = []
        correction_length, correction_area_to_mass, correction_mass = (
            correction if correction is not None else (-1, -1, 0.0)
        )
        # End change

        for length_bin in range(length_bins):
            for area_to_mass_bin in range(area_to_mass_bins):
                number = int(fragments[length_bin, area_to_mass_bin])
                if number > 0:
                    entity = ("debris", shell, length_bin, area_to_mass_bin)
                    additions.append((entity, number))

                    # Begin: Added this to correct the mass of the final accepted fragment
                    mass = number * float(
                        state.debris_mass_kg[length_bin, area_to_mass_bin]
                    )
                    if (
                        length_bin == correction_length
                        and area_to_mass_bin == correction_area_to_mass
                    ):
                        mass -= correction_mass
                    total_masses.append(mass)
                    # End change

        # Begin: Added this to account for ejecta in the surviving target's mass
        if (
            self.enforce_mass_conservation
            and specific_energy < self.catastrophic_threshold
        ):
            target_masses = getattr(state, f"{target[0]}_total_mass_kg")
            target_index = target[1:] if target[0] == "debris" else (shell, target_age)
            target_masses[target_index] += projectile_mass - sum(total_masses)
        # End change

        if len(additions) > 0:
            # state.add_entities(additions)

            # Begin: Replaced with this to add fragments with their corrected masses
            state.add_entities(additions, total_masses_kg=total_masses)
            # End change

        summary["fragments_added_per_shell"][shell] += int(fragments.sum())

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

    # def sample_fragment_histogram(self, state, reference_mass, largest_length, rng):
    # """Sample one breakup and return integer fragment counts with shape [L, Q]."""

    # Begin: Replaced with this to return mass corrections and sampling diagnostics
    def sample_fragment_histogram(
        self, state, reference_mass, largest_length, rng, mass_budget=None
    ):
        """Return counts, terminal correction, skipped count, and rejected sampled mass."""
        # End change

        length_edges = state.length_edges_m
        length_bins = len(length_edges) - 1
        area_to_mass_bins = len(state.area_to_mass_edges_m2_per_kg) - 1
        fragments = np.zeros((length_bins, area_to_mass_bins), dtype=int)

        # Step 1 - Number of fragments in each length bin
        # expected = self.expected_fragments_per_length_bin(
        # length_edges, reference_mass, largest_length
        # )
        # total_expected = expected.sum()

        # Begin: Replaced with this to reuse length probabilities across collisions
        distribution = self.length_distributions.get(largest_length)
        if distribution is None:
            weights = self.expected_fragments_per_length_bin(
                length_edges, 1.0, largest_length
            )
            total_weight = float(weights.sum())
            probabilities = weights / total_weight if total_weight > 0.0 else weights
            distribution = (weights, total_weight, probabilities)
            self.length_distributions[largest_length] = distribution

        weights, total_weight, length_probabilities = distribution
        scale = reference_mass**self.mass_exponent
        total_expected = total_weight * scale
        # End change

        if total_expected <= 0.0:
            # return fragments

            # Begin: Replaced with this to return consistent results for an empty cloud
            return fragments, None, 0, 0.0
            # End change

        if self.fragment_count_sampling == "poisson":
            # Independent Poisson number in every length bin
            # per_length_bin = rng.poisson(expected)
            # Begin: Replaced with this to scale Poisson counts from cached length weights
            per_length_bin = rng.poisson(weights * scale)
            # End change

        else:
            # The SBM gives one total number. Round it stochastically so the average stays exactly N, then share it out between the bins
            whole_part = math.floor(total_expected)
            fraction = total_expected - whole_part
            total = whole_part
            if rng.random() < fraction:
                total += 1
            # per_length_bin = rng.multinomial(total, expected / total_expected)
            # Begin: Replaced with this to reuse probabilities and handle an exhausted budget
            per_length_bin = rng.multinomial(total, length_probabilities)

        if mass_budget is not None and mass_budget <= 0.0:
            return fragments, None, int(per_length_bin.sum()), 0.0
        remaining_mass = mass_budget
        # End change

        # Step 2 - Split each length bin into area-to-mass bins
        for length_bin in range(length_bins):
            number = int(per_length_bin[length_bin])
            if number == 0:
                continue

            probabilities = self.area_to_mass_probabilities[length_bin]

            if self.clip_area_to_mass_to_edges:
                # Rows already sum to one
                fragments[length_bin] = rng.multinomial(number, probabilities)
            else:
                # Add an extra "outside the edges" category, then throw it away
                outside = max(0.0, 1.0 - probabilities.sum())
                extended = np.append(probabilities, outside)
                extended = extended / extended.sum()
                drawn = rng.multinomial(number, extended)
                fragments[length_bin] = drawn[:-1]
            # return fragments
            # Begin: Replaced with this to stop at the mass limit and correct the final fragment

            if mass_budget is not None:
                masses = state.debris_mass_kg[length_bin]
                row_mass = float(fragments[length_bin] @ masses)
                if row_mass > remaining_mass:
                    row_count = int(fragments[length_bin].sum())
                    area_to_mass_bin, correction_mass = self.enforce_mass_budget(
                        fragments[length_bin], masses, remaining_mass, rng
                    )
                    removed_count = (
                        row_count
                        - int(fragments[length_bin].sum())
                        + int(per_length_bin[length_bin + 1 :].sum())
                    )
                    correction = (
                        (length_bin, area_to_mass_bin, correction_mass)
                        if area_to_mass_bin is not None
                        else None
                    )
                    return (
                        fragments,
                        correction,
                        removed_count,
                        row_mass - remaining_mass,
                    )
                remaining_mass -= row_mass
                if remaining_mass <= 0.0:
                    return (
                        fragments,
                        None,
                        int(per_length_bin[length_bin + 1 :].sum()),
                        0.0,
                    )
        return fragments, None, 0, 0.0
        # End change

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
    #                                Mass conservation
    # ---------------------------------------------------------------------------------

    # def enforce_mass_budget(self, state, fragments, mass_budget):
    # """Remove the heaviest fragments until the cloud fits in the mass budget.
    # Begin: Replaced with this to enforce the budget on one length-bin row
    def enforce_mass_budget(self, fragments, masses, mass_budget, rng):
        """Remove fragments after the cutoff; return the terminal mass correction."""
        remaining = fragments.copy()
        number = int(remaining.sum())
        # End change

        # Changes fragments in place. Returns (number removed, mass removed in kg).
        # """
        # masses = state.debris_mass_kg
        # total_mass = float((fragments * masses).sum())
        # if total_mass <= mass_budget:
        # return 0, 0.0
        # Begin: Replaced with this to remove identical-mass fragments in bulk
        while number > 1:
            if np.count_nonzero(remaining) == 1:
                area_to_mass_bin = int(np.argmax(remaining))
                count = int(remaining[area_to_mass_bin])
                fragment_mass = float(masses[area_to_mass_bin])
                needed = count - math.ceil(mass_budget / fragment_mass)
                number_to_remove = min(count, needed)
                fragments[area_to_mass_bin] -= number_to_remove
                correction_mass = (
                    count - number_to_remove
                ) * fragment_mass - mass_budget
                if correction_mass > 0.0:
                    return area_to_mass_bin, correction_mass
                return None, 0.0
            # End change

            # excess = total_mass - mass_budget
            # removed_count = 0
            # removed_mass = 0.0
            # Begin: Replaced with this to locate the cutoff within a bounded random ordering
            if number <= 4096:
                order = np.repeat(np.arange(len(remaining)), remaining)
                rng.shuffle(order)
                cumulative_mass = np.cumsum(masses[order])
                last = min(
                    number - 1, int(np.searchsorted(cumulative_mass, mass_budget))
                )
                fragments -= np.bincount(order[last + 1 :], minlength=len(fragments))
                previous_mass = float(cumulative_mass[last - 1]) if last else 0.0
                area_to_mass_bin = int(order[last])
                return area_to_mass_bin, float(masses[area_to_mass_bin]) - (
                    mass_budget - previous_mass
                )
            # End change

            # Visit histogram cells from heaviest to lightest representative fragment
            # order = np.argsort(masses, axis=None)[::-1]
            # for flat_index in order:
            # if excess <= 0.0:
            # break
            # Begin: Replaced with this to narrow large rows without expanding every fragment
            mean_mass = float(remaining @ masses) / number
            size = min(number - 1, max(1, int(mass_budget / mean_mass)))
            selected = rng.multivariate_hypergeometric(remaining, size)
            selected_mass = float(selected @ masses)
            if selected_mass <= mass_budget:
                mass_budget -= selected_mass
                if mass_budget <= 0.0:
                    fragments -= remaining - selected
                    return None, 0.0
                remaining -= selected
                number -= size
            else:
                fragments -= remaining - selected
                remaining = selected
                number = size
            # End change

            # length_bin, area_to_mass_bin = np.unravel_index(flat_index, masses.shape)
            # count = int(fragments[length_bin, area_to_mass_bin])
            # if count == 0:
            # continue

            # fragment_mass = float(masses[length_bin, area_to_mass_bin])

            # Remove just enough fragments from this cell to clear the excess
            # needed = math.ceil(excess / fragment_mass)
            # number_to_remove = min(count, needed)

            # fragments[length_bin, area_to_mass_bin] -= number_to_remove
            # removed_count += number_to_remove
            # removed_mass += number_to_remove * fragment_mass
            # excess -= number_to_remove * fragment_mass

        # return removed_count, removed_mass
        # Begin: Replaced with this to fit the terminal fragment into the remaining mass
        area_to_mass_bin = int(np.argmax(remaining))
        return area_to_mass_bin, float(masses[area_to_mass_bin]) - mass_budget
        # End change

    # ---------------------------------------------------------------------------------
    #                                  Small helpers
    # ---------------------------------------------------------------------------------

    def participants_available(self, state, first, second):
        counts = state.get_entity_counts([first, second])
        if first == second:
            # Two objects from the same class: need at least two of them
            return counts[0] >= 2
        return counts[0] >= 1 and counts[1] >= 1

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

    # def remove_one(self, state, entity, rng):
    #     if entity[0] == "debris":
    #         state.remove_entities([(entity, 1)])
    #     else:
    #         state.remove_satelites([(entity, 1)], random_generator=rng)
    # Begin: Replaced with this to remove the selected age and return its actual mass
    def remove_one(self, state, entity, rng, age=None):
        if entity[0] == "debris":
            return float(state.remove_entities([(entity, 1)])[0])
        return float(
            state.remove_satelites([(entity, 1)], ages=[age], random_generator=rng)[0]
        )

    # End change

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
