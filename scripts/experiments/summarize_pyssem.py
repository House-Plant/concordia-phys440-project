"""Summarize pySSEM comparisons for a provenance-linked growth figure suite."""

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, NullFormatter

from tools.validation.pyssem import collect_scenarios, write_json


def save_figure(fig, directory, stem):
    fig.savefig(directory / f"{stem}.png", dpi=180)
    fig.savefig(directory / f"{stem}.svg")
    plt.close(fig)


def final_population_figure(cases, summary, directory, from_cutoff=False):
    """Identify model predictions directly and give explicit count/ratio tables."""
    growth_values = sorted(summary.growth_years.unique())
    pmd_values = sorted(summary.pmd.unique())
    blue, orange = "#23679b", "#c7522c"

    def count_label(value, position=None):
        if value >= 1e9:
            return f"{value / 1e9:g} billion"
        return f"{value / 1e6:g} million"

    def table_count(value):
        if value >= 1e9:
            return f"{value / 1e9:.2f} billion"
        return f"{value / 1e6:.1f} million"

    maximum = max(
        max(max(case["endpoints"]) for case in cases.values()),
        float(summary.inactive_pyssem.max()),
    )
    minimum = float(summary.inactive_pyssem.min())
    initial = float(summary.initial_inactive.iloc[0])
    if from_cutoff:
        minimum = min(minimum, float(summary.initial_inactive.min()))
        maximum = max(maximum, float(summary.initial_inactive.max()))
    fig = plt.figure(figsize=(14, 8.5))
    grid = fig.add_gridspec(
        2,
        len(growth_values),
        height_ratios=[3.5, 1.35],
        left=0.125,
        right=0.98,
        bottom=0.23,
        top=0.81,
        hspace=0.29,
        wspace=0.18,
    )
    first_axis = None
    for column, growth in enumerate(growth_values):
        axis = fig.add_subplot(grid[0, column], sharey=first_axis)
        if first_axis is None:
            first_axis = axis
        references, means = [], []
        for index, pmd in enumerate(pmd_values):
            case = cases[growth, pmd]
            endpoints = np.asarray(case["endpoints"])
            last = case["comparison"].iloc[-1]
            references.append(float(last.inactive_count_reference))
            means.append(float(last.inactive_count_mean))
            axis.scatter(
                index + np.linspace(-0.09, 0.09, len(endpoints)),
                endpoints,
                color=blue,
                alpha=0.45,
                s=30,
                zorder=3,
            )
            axis.scatter(
                index,
                last.inactive_count_mean,
                marker="D",
                s=100,
                color=blue,
                edgecolor="white",
                linewidth=1.2,
                zorder=5,
            )
        axis.plot(
            range(len(pmd_values)),
            references,
            color=orange,
            marker="s",
            markersize=9,
            markeredgecolor="white",
            linewidth=2.5,
            zorder=6,
        )
        for index, value in enumerate(references):
            axis.annotate(
                f"{value / 1e6:.1f}M",
                (index, value),
                xytext=(0, -19),
                textcoords="offset points",
                ha="center",
                color=orange,
                fontsize=11,
                fontweight="bold",
            )
        if from_cutoff:
            axis.plot(
                range(len(pmd_values)),
                [
                    float(
                        cases[growth, p]["comparison"].iloc[0].inactive_count_reference
                    )
                    for p in pmd_values
                ],
                color="0.45",
                linestyle="--",
                linewidth=1,
                zorder=1,
            )
        else:
            axis.axhline(initial, color="0.45", linestyle="--", linewidth=1, zorder=1)
        axis.set(
            title=f"{growth:g} years of launches + 100 years without launches\n"
            f"Final count at simulation year {growth + 100:g}",
            xlabel="Post-mission disposal success",
        )
        axis.set_xticks(range(len(pmd_values)), [f"{p:.0%}" for p in pmd_values])
        axis.set_xlim(-0.4, len(pmd_values) - 0.6)
        axis.set_yscale("log")
        axis.set_ylim(minimum * 0.35, maximum * 1.65)
        axis.yaxis.set_major_formatter(FuncFormatter(count_label))
        axis.yaxis.set_minor_formatter(NullFormatter())
        axis.tick_params(labelsize=11)
        axis.grid(axis="y", alpha=0.2)
        axis.spines[["top", "right"]].set_visible(False)
        if column == 0:
            axis.set_ylabel(
                "Final inactive objects\n(logarithmic scale)",
                fontsize=11,
            )
        else:
            axis.tick_params(axis="y", labelleft=True)

        table_axis = fig.add_subplot(grid[1, column])
        table_axis.axis("off")
        table = table_axis.table(
            cellText=[
                ["Our ensemble mean", *[table_count(v) for v in means]],
                ["pySSEM prediction", *[table_count(v) for v in references]],
                [
                    "Our mean / pySSEM",
                    *[f"{mean / ref:.2f}x" for mean, ref in zip(means, references)],
                ],
            ],
            colLabels=["PMD success", *[f"{p:.0%}" for p in pmd_values]],
            colWidths=[0.4, *[0.6 / len(pmd_values)] * len(pmd_values)],
            cellLoc="center",
            loc="center",
            bbox=[0, 0, 1, 1],
        )
        table.auto_set_font_size(False)
        table.set_fontsize(10.5)
        for (row, col), cell in table.get_celld().items():
            cell.set_edgecolor("#d8dde1")
            cell.set_linewidth(0.7)
            if row == 0:
                cell.set_facecolor("#edf0f2")
                cell.set_text_props(weight="bold")
            elif row == 1:
                cell.set_facecolor("#edf5fb")
                cell.set_text_props(color=blue)
            elif row == 2:
                cell.set_facecolor("#fff0e8")
                cell.set_text_props(color=orange, weight="bold")

    fig.suptitle(
        "Our stochastic model versus pySSEM", y=0.985, fontsize=20, weight="bold"
    )
    fig.text(
        0.5,
        0.935,
        "Final inactive populations after shared launch-cutoff initialization and 100 no-launch years"
        if from_cutoff
        else "Final inactive populations after the same 100-year no-launch follow-up; shared logarithmic scale",
        ha="center",
        fontsize=13,
    )
    fig.legend(
        handles=[
            Line2D(
                [],
                [],
                marker="o",
                linestyle="",
                color=blue,
                alpha=0.45,
                label="Our model: individual runs (10 per setting)",
            ),
            Line2D(
                [],
                [],
                marker="D",
                linestyle="",
                color=blue,
                label="Our model: mean of those 10 runs",
            ),
            Line2D(
                [],
                [],
                marker="s",
                color=orange,
                linewidth=2.5,
                label="pySSEM: one model prediction per setting",
            ),
        ],
        loc="upper center",
        bbox_to_anchor=(0.53, 0.903),
        ncol=3,
        fontsize=10,
        frameon=False,
    )
    fig.text(
        0.5,
        0.16,
        "Inactive = debris fragments of at least 1 mm plus derelict spacecraft. "
        "Orange labels give pySSEM counts in millions (M).",
        ha="center",
        fontsize=10.5,
    )
    fig.text(
        0.5,
        0.117,
        "Ratio 1 = equal final counts; ratio above 1 = our model predicts more. "
        + (
            "Dashed lines = launch-cutoff inventories for each setting."
            if from_cutoff
            else f"Dashed line = initial inactive inventory ({initial / 1e6:.1f} million)."
        ),
        ha="center",
        fontsize=10.5,
    )
    fig.text(
        0.5,
        0.074,
        "pySSEM is a separate continuous population model. Retirement, breakup "
        "and population-bin assumptions differ between models.",
        ha="center",
        fontsize=10,
        color="0.3",
    )
    save_figure(fig, directory, "03_final_inactive_populations")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference_directory", type=Path)
    parser.add_argument("source_figures", type=Path)
    parser.add_argument("--tests-json", type=Path, required=True)
    args = parser.parse_args()
    directory = args.reference_directory.resolve()
    figure_source = args.source_figures.resolve()
    source_provenance = json.loads((figure_source / "provenance.json").read_text())
    source_summary = Path(source_provenance["source"])
    source_hash = hashlib.sha256(source_summary.read_bytes()).hexdigest()
    if source_hash != source_provenance["source_sha256"]:
        raise ValueError(
            "Original figure source hash does not match the experiment summary."
        )
    tests = json.loads(args.tests_json.read_text())
    if tests["exit_code"] != 0:
        raise ValueError("The correctness test run did not pass.")
    groups = collect_scenarios([source_summary.parent])
    cases = {}
    rows = []
    source_paths = set()
    protocols = set()
    for path in sorted(directory.glob("*/metadata.json")):
        metadata = json.loads(path.read_text())
        protocol = metadata.get("initialization", {}).get(
            "protocol", "original_initial_environment"
        )
        protocols.add(protocol)
        if metadata["status"] != "complete":
            raise ValueError(f"Incomplete reference: {path.parent}")
        if metadata["minimum_length_m"] != 0.001:
            raise ValueError("The growth60 comparison requires the full 1 mm cutoff.")
        key = metadata["physical_key"]
        if key not in groups:
            raise ValueError(
                "Reference scenario does not belong to the original figure source."
            )
        group = groups[key]
        expected = {case["path"] for case in group["cases"]}
        if set(metadata["source_cases"]) != expected:
            raise ValueError("Reference is paired with different stochastic cases.")
        source_paths.update(expected)
        original = group["metadata"]
        growth, pmd = original["growth_years"], original["pmd"]
        case_key = (growth, pmd)
        if case_key in cases:
            raise ValueError(f"Duplicate physical scenario: {case_key}")
        comparison = pd.read_csv(path.parent / "comparisons/baseline/global.csv")
        if not np.isfinite(comparison.select_dtypes("number").to_numpy()).all():
            raise ValueError("Nonfinite comparison statistics.")
        first, last = comparison.iloc[0], comparison.iloc[-1]
        if not np.allclose(
            [first.active_count_reference, first.inactive_count_reference],
            [first.active_count_mean, first.inactive_count_mean],
            rtol=1e-12,
            atol=1e-7,
        ):
            raise ValueError("Initial global population counts do not agree.")
        expected_start = growth if protocol == "launch_cutoff_ensemble_mean" else 0
        if abs(first.year - expected_start) > 1e-9:
            raise ValueError("Comparison does not start at the declared initial state")
        histories = []
        for source_case in group["cases"]:
            history = pd.read_csv(
                Path(source_case["path"]) / "environment.csv",
                usecols=[
                    "year",
                    "active_count",
                    "derelict_count",
                    "debris_ge_0.001_m",
                ],
            )
            if abs(history.year.iloc[-1] - last.year) > 1e-9:
                raise ValueError("Mismatched stochastic/reference horizon.")
            histories.append(
                history.iloc[-1].derelict_count + history.iloc[-1]["debris_ge_0.001_m"]
            )
        cases[case_key] = dict(
            comparison=comparison, endpoints=histories, directory=path.parent
        )
        ref, mean = last.inactive_count_reference, last.inactive_count_mean
        rows.append(
            dict(
                growth_years=growth,
                nfl_years=original["nfl_years"],
                end_year=float(last.year),
                pmd=pmd,
                seeds=len(histories),
                inactive_stochastic_mean=mean,
                inactive_stochastic_std=last.inactive_count_std,
                inactive_stochastic_p10=last.inactive_count_p10,
                inactive_stochastic_p90=last.inactive_count_p90,
                inactive_pyssem=ref,
                stochastic_mean_over_pyssem=mean / ref,
                active_stochastic_mean=last.active_count_mean,
                active_pyssem=last.active_count_reference,
                initial_inactive=first.inactive_count_reference,
                reference_wall_s=metadata["wall_s"],
                reference_start_year=float(first.year),
            )
        )
    if len(cases) != len(groups):
        raise ValueError("Missing reference scenarios from the original experiment.")
    if len(protocols) != 1:
        raise ValueError("Mixed initialization protocols cannot share an overview")
    from_cutoff = protocols == {"launch_cutoff_ensemble_mean"}
    summary = pd.DataFrame(rows).sort_values(["growth_years", "pmd"])
    if len(source_paths) != source_provenance["rows"] or summary.seeds.sum() != len(
        source_paths
    ):
        raise ValueError(
            "Comparison does not cover every original realization exactly once."
        )
    summary.to_csv(directory / "comparison_summary.csv", index=False)
    growth_values = sorted(summary.growth_years.unique())
    pmd_values = sorted(summary.pmd.unique())
    colors = dict(stochastic="#23679b", reference="#c7522c")
    for metric, title, stem in (
        ("active_count", "Active satellites", "01_active_population_histories"),
        (
            "inactive_count",
            "Inactive objects: fragments and derelicts",
            "02_inactive_population_histories",
        ),
    ):
        fig, axes = plt.subplots(
            len(growth_values), len(pmd_values), figsize=(14, 8), squeeze=False
        )
        for row, growth in enumerate(growth_values):
            for column, pmd in enumerate(pmd_values):
                frame = cases[growth, pmd]["comparison"]
                axis = axes[row, column]
                axis.fill_between(
                    frame.year,
                    frame[f"{metric}_p10"],
                    frame[f"{metric}_p90"],
                    color=colors["stochastic"],
                    alpha=0.18,
                )
                axis.plot(
                    frame.year,
                    frame[f"{metric}_mean"],
                    color=colors["stochastic"],
                    lw=1.8,
                )
                axis.plot(
                    frame.year,
                    frame[f"{metric}_reference"],
                    color=colors["reference"],
                    lw=1.8,
                )
                axis.axvline(growth, color="0.4", linestyle=":", linewidth=1)
                axis.set_title(
                    f"{growth:g} launch years + 100 no-launch years | PMD {pmd:.0%}",
                    fontsize=10,
                )
                axis.set_xlabel("Simulation time (years)")
                axis.set_ylabel("Object count")
                if metric == "inactive_count":
                    axis.set_yscale("log")
                    axis.set_ylabel("Object count (log scale)")
                else:
                    axis.ticklabel_format(axis="y", style="sci", scilimits=(0, 0))
                axis.grid(alpha=0.2)
        fig.suptitle(
            f"{title}\nGrowth60 versus MOCAT-pySSEM from shared launch-cutoff states"
            if from_cutoff
            else f"{title}\nGrowth60 versus independent MOCAT-pySSEM references",
            fontsize=15,
        )
        fig.legend(
            handles=[
                Line2D(
                    [], [], color=colors["stochastic"], label="Stochastic ensemble mean"
                ),
                Line2D([], [], color=colors["reference"], label="pySSEM reference"),
                Patch(
                    color=colors["stochastic"],
                    alpha=0.18,
                    label="Realization 10th–90th percentiles",
                ),
                Line2D([], [], color="0.4", linestyle=":", label="Launches stop"),
            ],
            loc="lower center",
            ncol=4,
            fontsize=10,
        )
        fig.tight_layout(rect=(0, 0.06, 1, 0.93), h_pad=2)
        save_figure(fig, directory, stem)

    final_population_figure(cases, summary, directory, from_cutoff)

    largest = (
        summary.loc[np.abs(np.log(summary.stochastic_mean_over_pyssem)).idxmax()]
        if from_cutoff
        else summary.loc[summary.stochastic_mean_over_pyssem.idxmax()]
    )
    table = ["Launch years | PMD | Our final mean | pySSEM final | Mean / pySSEM"]
    table += [
        f"{r.growth_years:12g} | {r.pmd:3.0%} | {r.inactive_stochastic_mean:14,.0f} | "
        f"{r.inactive_pyssem:12,.0f} | {r.stochastic_mean_over_pyssem:8.2f}x"
        for r in summary.itertuples()
    ]
    scope_notes = (
        "Each reference starts at the mean full joint population recovered from its ten saved stochastic realizations at launch cessation (year 30 or 50), then runs 100 years with launches disabled. Every reconstructed cutoff matches saved age/length counts and shell masses. Initial active/inactive counts match the ensemble at that cutoff. Native exponential retirement still collapses satellite ages. Fixed native fragment-species masses are pooled per joint length/A-to-M bin across shells, preserving global initial debris mass; intact native species retain representative satellite masses.\n\n"
        if from_cutoff
        else "Each reference uses 30 or 50 years of linear launches, followed by 100 years without launches. Initial active and total inactive counts agree in every scenario.\n\n"
    )
    ordering = (
        "Our final counts are higher in all six scenarios."
        if (summary.stochastic_mean_over_pyssem > 1).all()
        else "Our final counts are lower in all six scenarios."
        if (summary.stochastic_mean_over_pyssem < 1).all()
        else "The ordering of final counts varies by scenario."
    )
    notes = (
        (
            "Growth60 launch-cutoff comparison with MOCAT-pySSEM\n\n"
            if from_cutoff
            else "Growth60 comparison with MOCAT-pySSEM\n\n"
        )
        + f"Scope: all {len(source_paths)} saved realizations behind {figure_source.name}; "
        f"{len(summary)} separately run pySSEM references, with a 1 mm cutoff. "
        + scope_notes
        + "Observed differences\n"
        + ordering
        + " Inactive means fragments plus derelicts; native "
        "pySSEM cannot cleanly separate these because its PMD receiver also receives fragments.\n\n"
        + "\n".join(table)
        + "\n\n"
        f"The largest gap is {largest.growth_years:g} launch years / {largest.pmd:.0%} PMD: "
        f"{largest.inactive_stochastic_mean / 1e9:.2f} billion versus "
        f"{largest.inactive_pyssem / 1e6:.1f} million inactive objects "
        f"({largest.stochastic_mean_over_pyssem:.0f}x).\n\n"
        "Why they might differ\n"
        "- Retirement: our fixed 15-year, age-binned service life differs from pySSEM's "
        "continuous exponential retirement; this changes active populations and post-launch tails.\n"
        "- Breakup and damage: our disabling, surviving cratered targets, mass correction and "
        "evolving pool masses differ from native pySSEM's collision losses and breakup tables. "
        "These differences can change debris feedback.\n"
        "- Population bins: mapping joint length/area-to-mass cells into fixed mass species "
        "averages collision areas and drag properties. Native self-pair counting, A/M sampling "
        "and boundary-radius drag also differ.\n"
        "- Statistics: nonlinear stochastic dynamics need not average to a deterministic ODE "
        "trajectory; ten seeds show substantial spread. The original growth60 endpoint figures "
        "use medians, whereas these comparisons use ensemble means as proposed in the paper.\n\n"
        "These are plausible contributors, not an isolated causal attribution. The comparisons "
        "show disagreement; they do not establish which model is more accurate or validate a "
        "cascade probability.\n\n"
        "Checks: "
        + "; ".join(tests["summary"])
        + ". All six reference integrations completed; "
        "all 60 source cases are paired exactly once. Test success checks the implementation, "
        "not agreement between physical models.\n\n"
        "Plots: 01 active histories; 02 inactive histories; 03 final inactive populations. "
        "Each is saved as PNG and SVG. Per-scenario folders also contain comparisons for "
        "the whole environment and 300-400, 500-600 and 1150-1250 km regions. Bands show "
        "realization percentiles, not confidence intervals for the mean.\n"
    )
    (directory / "comparison_notes.txt").write_text(notes)
    log = Path(tests["log"])
    (directory / "pytest.log").write_text(log.read_text())
    tests["log"] = "pytest.log"
    write_json(directory / "test_results.json", tests)
    generated = [
        *sorted(directory.glob("0*.png")),
        *sorted(directory.glob("0*.svg")),
        directory / "comparison_notes.txt",
        directory / "comparison_summary.csv",
    ]
    write_json(
        directory / "comparison_provenance.json",
        dict(
            source_figures=str(figure_source),
            source_summary=str(source_summary),
            source_summary_sha256=source_hash,
            source_cases=sorted(source_paths),
            reference_count=len(summary),
            initialization_protocol=next(iter(protocols)),
            reference_start_years=sorted(
                summary.reference_start_year.unique().tolist()
            ),
            checks="all source cases paired; initial counts match; all references complete",
            files_sha256={
                p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in generated
            },
            script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        ),
    )
    manifest_path = directory / "suite.json"
    manifest = json.loads(manifest_path.read_text())
    manifest.update(
        status="complete",
        completed_reference_count=len(summary),
        source_realizations_compared=len(source_paths),
        source_figures=str(figure_source),
        overview_plot_count=3,
        per_scenario_plot_count=len(
            list(directory.glob("*/comparisons/baseline/*.png"))
        ),
        summary_csv="comparison_summary.csv",
        notes="comparison_notes.txt",
    )
    write_json(manifest_path, manifest)
    print(summary.to_string(index=False))
    print(f"Saved three overview plots, CSV summary and brief notes to {directory}")


if __name__ == "__main__":
    main()
