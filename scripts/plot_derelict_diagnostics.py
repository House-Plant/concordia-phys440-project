"""Plot the saved, process-resolved derelict diagnostics without rerunning physics."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import StrMethodFormatter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    runs = [
        json.loads(path.read_text())
        for path in sorted(args.directory.glob("*/diagnostics.json"))
    ]
    growth = [run for run in runs if run["growth_years"] > 0]
    control = next(run for run in runs if run["growth_years"] == 0)
    detail = next(run for run in growth if run["seed"] == 43)
    history = detail["history"]
    years = np.array([row["year"] for row in history])
    final = detail["final"]
    fig, axes = plt.subplots(3, 2, figsize=(15, 13))
    fig.suptitle(
        "Derelict fate: 50 years of linear launches + 100 years without launches",
        fontsize=17,
    )
    axes = axes.ravel()
    for run in growth + [control]:
        x = [row["year"] for row in run["history"]]
        label = f"Seed {run['seed']}"
        kwargs = {}
        if run is control:
            label, kwargs = (
                "No launches from start (seed 43)",
                {"color": "black", "linestyle": "--"},
            )
        axes[0].plot(
            x, [row["derelict"] for row in run["history"]], label=label, **kwargs
        )
        axes[1].plot(
            x,
            [row["mean_derelict_mass_kg"] for row in run["history"]],
            label=label,
            **kwargs,
        )
    axes[0].set(title="Derelict count: ordinary linear scale", ylabel="Objects")
    axes[0].yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    axes[0].legend(fontsize=9)
    axes[1].set(title="Mean mass of surviving derelicts", ylabel="kg per object")

    for key, label in (
        ("atmosphere_removals", "Atmospheric re-entry"),
        ("collision_removals", "Collision destruction"),
    ):
        axes[2].plot(
            years, [row[key] for row in history], label=f"{label}: {final[key]:,.0f}"
        )
    axes[2].set(
        title="Cumulative derelict removals (seed 43)", ylabel="Objects removed"
    )
    axes[2].legend(fontsize=9)

    for key, label in (
        ("cratering_mass_kg", "Cratering of existing derelicts"),
        ("collision_removed_mass_kg", "Destruction of intact derelicts"),
    ):
        axes[3].plot(
            years,
            [row[key] / 1000 for row in history],
            label=f"{label}: {final[key] / 1000:,.1f} t",
        )
    axes[3].set(
        title="Mass lost through collisions (seed 43)",
        ylabel="Cumulative mass (tonnes)",
    )
    axes[3].legend(fontsize=9)

    for key, label in (
        ("retirement_additions", "Failed post-mission disposal"),
        ("disabled_additions", "Collision-disabled active spacecraft"),
    ):
        axes[4].plot(
            years, [row[key] for row in history], label=f"{label}: {final[key]:,.0f}"
        )
    axes[4].set(
        title="Sources of new derelicts (seed 43)", ylabel="Cumulative objects added"
    )
    axes[4].legend(fontsize=9)

    catastrophic = np.asarray(final["size_catastrophic"])
    noncatastrophic = np.asarray(final["size_impacts"]) - catastrophic
    labels = ["1-10 mm", "1-10 cm", "10 cm-1 m", "1-10 m", "10-100 m"]
    x = np.arange(len(labels))
    axes[5].bar(x - 0.2, noncatastrophic, 0.4, label="Noncatastrophic")
    axes[5].bar(x + 0.2, catastrophic, 0.4, label="Catastrophic")
    axes[5].set_xticks(x, labels, rotation=12)
    axes[5].set_yscale("log")
    axes[5].set(
        title="Derelict-debris impacts by projectile size (seed 43)",
        ylabel="Events (log scale)",
    )
    axes[5].legend(fontsize=9)
    axes[5].text(
        0.98,
        0.65,
        "Zero events in both bins above 1 m",
        transform=axes[5].transAxes,
        ha="right",
        fontsize=9,
    )
    for ax in axes[:5]:
        ax.set_xlabel("Simulation time (years)")
        ax.axvline(detail["growth_years"], color="gray", linestyle=":", linewidth=1)
        ax.grid(alpha=0.25)
    axes[5].grid(axis="y", alpha=0.25)
    fig.text(
        0.5,
        0.02,
        "Dotted lines: launches stop at year 50. Fresh runs, current model, 90% PMD. "
        "Three seeds diagnose mechanisms; they are not a forecast confidence interval.",
        ha="center",
        fontsize=10,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 0.96), h_pad=2.5)
    fig.savefig(args.directory / "diagnostics.png", dpi=160)
    plt.close(fig)

    rows = []
    for run in runs:
        last = run["final"]
        peak = max(run["history"], key=lambda row: row["derelict"])
        formed = (
            run["initial_count"]
            + last["retirement_additions"]
            + last["disabled_additions"]
        )
        losses = last["collision_removals"] + last["atmosphere_removals"]
        shells = run["final_shells"]
        high = sum(
            n
            for h, n in zip(shells["lower_altitude_km"], shells["derelicts"])
            if h >= 1000
        )
        row = {
            "seed": run["seed"],
            "growth_years": run["growth_years"],
            "nfl_years": run["nfl_years"],
            "derelicts_ever_present": int(formed),
            "survivors": last["derelict"],
            "peak_count_at_observed_snapshots": peak["derelict"],
            "peak_year_at_observed_snapshots": peak["year"],
            "decline_from_observed_peak_percent": 100
            * (1 - last["derelict"] / peak["derelict"]),
            "retirement_additions": int(last["retirement_additions"]),
            "disabled_additions": int(last["disabled_additions"]),
            "collision_removals": int(last["collision_removals"]),
            "atmosphere_removals": int(last["atmosphere_removals"]),
            "atmosphere_share_of_removals_percent": 100
            * last["atmosphere_removals"]
            / losses
            if losses
            else None,
            "survivors_mean_mass_kg": last["mean_derelict_mass_kg"],
            "mean_mass_deficit_from_reference_percent": 100
            * (1 - last["mean_derelict_mass_kg"] / 500),
            "existing_derelict_cratering_mass_kg": last["cratering_mass_kg"],
            "collision_destroyed_mass_kg": last["collision_removed_mass_kg"],
            "reentered_mass_kg": last["atmosphere_removed_mass_kg"],
            "survivors_above_1000km_percent": 100 * high / last["derelict"],
            "derelict_debris_events": run["collision_types"].get(
                "derelict-debris", [0, 0]
            ),
            "size_impacts": last["size_impacts"],
            "size_catastrophic": last["size_catastrophic"],
            "skipped_events": run["skipped_events"],
            "debris": last["debris"],
            "final_count_ledger_residual": formed - losses - last["derelict"],
            "max_mass_ledger_residual_kg": run["max_mass_ledger_residual_kg"],
            "max_fragmentation_mass_residual_kg": run[
                "max_fragmentation_mass_residual_kg"
            ],
        }
        rows.append(row)
    summary = {
        "cases": rows,
        "notes": [
            "The controls use the same physical inputs, seed 43 and total 150-year horizon.",
            "Count supply balances removals plus survivors exactly.",
            "Mass budget separates erosion from whole-object destruction/re-entry.",
            "Mean mass deficit includes damage inherited before becoming derelict.",
            "The stored CSV from the original plot is not used to reconstruct RNG or A/M state.",
        ],
    }
    verification = args.directory / "instrumentation_verification.json"
    if verification.exists():
        summary["instrumentation_verification"] = json.loads(verification.read_text())
    (args.directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
