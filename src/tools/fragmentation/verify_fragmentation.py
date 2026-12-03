"""
File name: verify_fragmentation.py
Written by: Sabrina Buonamici #40287448
Description:

Checks the fragmentation module against what the NASA Standard Breakup Model expects,
with uncertainties from many random seeds. Makes three figures and prints a summary:

    1. Size distribution: sampled N(>= L_c) compared with N(>= L_c) = 0.1 M^0.75 L_c^-1.71
       for three breakup masses (like Figure 4 of Johnson et al. 2001).
    2. Power-law exponent: maximum likelihood estimate of the slope for every seed,
       compared with -1.71, with its standard error.
    3. Mass conservation: fragment mass / M for many catastrophic and non-catastrophic breakups
       (Krisko 2011: the fragments must weigh M on average).

Run it from the project folder (concordia-phys440-project):
    python src/verify_fragmentation.py
"""

import math
from types import SimpleNamespace

import matplotlib.pyplot as plt
import numpy as np

from tools.fragmentation.fragmentation import FragmentationModule

# Number of random seeds (independent repeats) for every check
Seeds = 200

# Histogram bins used for the check (same kind as the simulation: log-spaced)
Length_Edges = np.geomspace(1e-3, 10.0, 17)
Area_To_Mass_Edges = np.geomspace(1e-3, 10.0, 11)

# Colours: one per breakup mass
Colours = ["#257de0", "#f47230", "#00b894"]


def make_bins():
    """The few state values the fragmentation module needs: bin edges and representative masses."""

    # Representative length and area-to-mass of every bin: geometric centre
    length_centres = np.sqrt(Length_Edges[:-1] * Length_Edges[1:])
    area_to_mass_centres = np.sqrt(Area_To_Mass_Edges[:-1] * Area_To_Mass_Edges[1:])

    # NASA SBM average cross-sectional area (Johnson et al. 2001, eqs. 8 and 9)
    area = np.zeros(len(length_centres))
    for index in range(len(length_centres)):
        length = length_centres[index]
        if length < 0.00167:
            area[index] = 0.540424 * length**2
        else:
            area[index] = 0.556945 * length**2.0047077

    # Mass = area / (area-to-mass), Johnson et al. 2001 eq. 10
    mass = area[:, None] / area_to_mass_centres[None, :]

    return SimpleNamespace(
        length_edges_m=Length_Edges,
        area_to_mass_edges_m2_per_kg=Area_To_Mass_Edges,
        debris_mass_kg=mass,
    )


def make_module(settings):
    """Fragmentation module with the given settings, no summary table at exit."""
    settings["print_summary_at_exit"] = False
    module = FragmentationModule(settings)
    module.build_area_to_mass_table(make_bins())
    return module


def check_size_distribution(axis_counts, axis_ratio):
    """Figure 1: sampled N(>= L_c) against the NASA power law, mean and spread over the seeds."""

    # Pure power law: no 1 m limit and no mass conservation, so only the sampling is tested
    module = make_module(
        {
            "power_law_max_length_m": 1000.0,
            "cap_length_at_parent_size": False,
            "enforce_mass_conservation": False,
        }
    )
    bins = make_bins()
    masses = [10.0, 100.0, 1000.0]
    results = []

    for index in range(len(masses)):
        reference_mass = masses[index]
        expected = module.expected_fragments_per_length_bin(
            bins.length_edges_m, reference_mass, None
        )

        # One breakup per seed; cumulative count above every lower bin edge
        cumulative = np.zeros((Seeds, len(expected)))
        for seed in range(Seeds):
            rng = np.random.default_rng(seed)
            cloud = module.sample_power_law_clouds(expected, 1, rng)[0]
            per_length_bin = cloud.sum(axis=1)

            # N(>= L_i) = number in bin i and every larger bin
            cumulative[seed] = np.cumsum(per_length_bin[::-1])[::-1]

        mean = cumulative.mean(axis=0)
        spread = cumulative.std(axis=0, ddof=1)
        lower_edges = bins.length_edges_m[:-1]

        # The power law, as a continuous line. The bins stop at the largest edge L_max, so the
        # expected count above L is N(>= L) - N(>= L_max): fragments larger than L_max are not tracked
        largest = bins.length_edges_m[-1]
        beyond = module.cumulative_fragment_number(reference_mass, largest)
        lengths = np.geomspace(lower_edges[0], lower_edges[-1], 200)
        theory = module.cumulative_fragment_number(reference_mass, lengths) - beyond
        theory_at_edges = (
            module.cumulative_fragment_number(reference_mass, lower_edges) - beyond
        )
        colour = Colours[index]

        # Top panel: counts (log-log), simulation points with spread, power law line
        axis_counts.plot(
            lengths,
            theory,
            color=colour,
            linewidth=2,
            label=f"M = {reference_mass:g} kg: 0.1 M$^{{0.75}}$ $L_c^{{-1.71}}$",
        )
        axis_counts.errorbar(
            lower_edges,
            mean,
            yerr=spread,
            fmt="o",
            color=colour,
            markersize=5,
            capsize=3,
        )

        # Bottom panel: simulation / theory, with the spread expected from counting statistics
        keep = theory_at_edges >= 1.0
        ratio = mean[keep] / theory_at_edges[keep]
        ratio_error = spread[keep] / theory_at_edges[keep]
        axis_ratio.errorbar(
            lower_edges[keep],
            ratio,
            yerr=ratio_error,
            fmt="o-",
            color=colour,
            markersize=4,
            capsize=3,
            linewidth=1,
        )

        # Agreement in units of the standard error of the mean over the seeds
        standard_error = spread / math.sqrt(Seeds)
        pulls = (mean[keep] - theory_at_edges[keep]) / standard_error[keep]
        results.append(
            (
                reference_mass,
                theory_at_edges[0],
                mean[0],
                spread[0],
                np.abs(pulls).max(),
            )
        )

    axis_counts.set_xscale("log")
    axis_counts.set_yscale("log")
    axis_counts.set_ylabel("Fragments of length $\\geq L_c$")
    axis_counts.set_title(
        "Fragment size distribution: simulation (points) vs NASA SBM (lines)"
    )
    axis_counts.legend(frameon=False, fontsize=8)
    axis_counts.grid(alpha=0.3)

    axis_ratio.axhline(1.0, color="black", linewidth=1)
    axis_ratio.set_xscale("log")
    axis_ratio.set_ylim(0.0, 2.0)
    axis_ratio.set_xlabel("Characteristic length $L_c$ (m)")
    axis_ratio.set_ylabel("Simulation / SBM")
    axis_ratio.grid(alpha=0.3)

    return results


def check_exponent(axis):
    """Figure 2: maximum likelihood slope for every seed, compared with 1.71."""

    module = make_module({})
    L_min = 0.01
    estimates = np.zeros(Seeds)
    predicted_errors = np.zeros(Seeds)

    for seed in range(Seeds):
        rng = np.random.default_rng(seed)

        # Individual fragment lengths of one 1000 kg breakup (very large L_max: no truncation)
        lengths = module.generate_fragment_length(500.0, 500.0, L_min, 1e4, rng)
        n = len(lengths)

        # Maximum likelihood: b = n / sum(ln(L / L_min)), error b / sqrt(n)
        estimates[seed] = n / np.sum(np.log(lengths / L_min))
        predicted_errors[seed] = estimates[seed] / math.sqrt(n)

    mean = estimates.mean()
    spread = estimates.std(ddof=1)
    standard_error = spread / math.sqrt(Seeds)

    axis.hist(estimates, bins=25, color=Colours[0], edgecolor="white", linewidth=1)
    axis.axvline(1.71, color="black", linewidth=2, label="NASA SBM: 1.71")
    axis.axvline(
        mean,
        color=Colours[1],
        linewidth=2,
        linestyle="--",
        label=f"Mean: {mean:.4f} $\\pm$ {standard_error:.4f}",
    )
    axis.set_xlabel(
        "Fitted exponent $b$ in $N(\\geq L_c) \\propto L_c^{-b}$ (one breakup per seed)"
    )
    axis.set_ylabel("Number of seeds")
    axis.set_title(
        f"Power-law exponent over {Seeds} seeds (1000 kg breakup, $L_c \\geq$ 1 cm)"
    )
    axis.legend(frameon=False)
    axis.grid(alpha=0.3)

    return mean, standard_error, spread, predicted_errors.mean()


def check_mass_conservation(axis):
    """Figure 3: fragment cloud mass / M for many breakups, with mass conservation on."""

    module = make_module({})
    bins = make_bins()
    cases = [
        ("Catastrophic: 500 kg + 500 kg", 1000.0, 1000.0, 2 * 2.0),
        ("Non-catastrophic: 10 g hits 500 kg", 0.01 * 10.0**2, 0.01 * 10.0**2, 2 * 2.0),
    ]
    results = []

    for index in range(len(cases)):
        label, reference_mass, mass_budget, parent_length = cases[index]
        expected = module.cached_expected_fragments(
            bins, reference_mass, min(1.0, parent_length)
        )
        ratios = np.zeros(Seeds)

        for seed in range(Seeds):
            rng = np.random.default_rng(seed)
            tally = {"fragments_removed_for_mass": 0, "large_fragments_added": 0}

            # One breakup: power law fragments, then Krisko mass conservation
            clouds = module.sample_power_law_clouds(expected, 1, rng)
            module.conserve_mass(bins, clouds, mass_budget, parent_length, rng, tally)
            cloud_mass = (clouds[0] * bins.debris_mass_kg).sum()
            ratios[seed] = cloud_mass / mass_budget

        mean = ratios.mean()
        standard_error = ratios.std(ddof=1) / math.sqrt(Seeds)
        results.append((label, mean, standard_error, ratios.std(ddof=1)))

        positions = np.full(Seeds, index) + np.random.default_rng(1).uniform(
            -0.15, 0.15, Seeds
        )
        axis.scatter(positions, ratios, s=10, color=Colours[index], alpha=0.5)
        axis.errorbar(
            index,
            mean,
            yerr=standard_error,
            fmt="s",
            color="black",
            markersize=7,
            capsize=6,
        )

    axis.axhline(
        1.0, color="black", linewidth=1, linestyle="--", label="Exact mass conservation"
    )
    axis.set_xticks(range(len(cases)))
    axis.set_xticklabels([case[0] for case in cases])
    axis.set_ylabel("Fragment mass / M")
    axis.set_title(
        f"Mass conservation per breakup ({Seeds} seeds; black: mean $\\pm$ standard error)"
    )
    axis.legend(frameon=False)
    axis.grid(alpha=0.3)

    return results


def main():
    # Figure 1: size distribution
    figure, axes = plt.subplots(
        2, 1, figsize=(8, 7), sharex=True, gridspec_kw={"height_ratios": [3, 1]}
    )
    size_results = check_size_distribution(axes[0], axes[1])
    figure.tight_layout()
    figure.savefig("verification_size_distribution.png", dpi=200)

    # Figure 2: exponent
    figure, axis = plt.subplots(figsize=(8, 4.5))
    exponent_results = check_exponent(axis)
    figure.tight_layout()
    figure.savefig("verification_exponent.png", dpi=200)

    # Figure 3: mass conservation
    figure, axis = plt.subplots(figsize=(8, 4.5))
    mass_results = check_mass_conservation(axis)
    figure.tight_layout()
    figure.savefig("verification_mass_conservation.png", dpi=200)

    # Summary table
    print()
    print("=" * 74)
    print(
        "             FRAGMENTATION VERIFICATION (" + str(Seeds) + " seeds per check)"
    )
    print("=" * 74)
    print("1. Size distribution, N(>= 1 mm) per breakup")
    for reference_mass, theory, mean, spread, worst_pull in size_results:
        print(
            f"   M = {reference_mass:>6g} kg | SBM {theory:>12,.0f} | simulation {mean:>12,.0f} +/- {spread:,.0f} | worst bin off by {worst_pull:.1f} standard errors"
        )
    mean, standard_error, spread, predicted = exponent_results
    print("2. Power-law exponent (maximum likelihood)")
    print(
        f"   b = {mean:.4f} +/- {standard_error:.4f} (expected 1.71, difference {(mean - 1.71) / standard_error:+.1f} standard errors)"
    )
    print(
        f"   spread between seeds {spread:.4f}, predicted b/sqrt(n) = {predicted:.4f}"
    )
    print("3. Mass conservation, fragment mass / M")
    for label, mean, standard_error, spread in mass_results:
        print(
            f"   {label:<38} {mean:.4f} +/- {standard_error:.4f} (one breakup varies by {spread:.2f})"
        )
    print("=" * 74)
    print(
        "Figures saved: verification_size_distribution.png, verification_exponent.png, verification_mass_conservation.png"
    )


if __name__ == "__main__":
    main()
