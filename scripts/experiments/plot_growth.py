"""Plot growth ensembles with median/mean markers and empirical seed-spread bars."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter, NullFormatter

COLORS = {30: "#2d73b9", 50: "#ce702c"}
THRESHOLDS = (0.001, 0.01, 0.1)
SIZE_LABELS = ("At least 1 mm", "At least 1 cm", "At least 10 cm")
SPREAD = "Whiskers: 10th–90th percentiles across seeds; not confidence intervals."
SCOPE = "Linear launches; 100 years without launches; 10 seeds per condition. Seed spread excludes physical-input uncertainty."
CAPTION_OVERRIDES = {
    stem: {
        "scope": "Linear launch projection with 10 seeds per condition set. Uncertainty does not include sensitivity testing.",
        "spread": "Whiskers: 10th - 90th percentiles across seeds",
    }
    for stem in (
        "02_post_launch_growth",
        "03_catastrophic_collision_rates",
        "04_creation_and_removal",
    )
}
CAPTION_OVERRIDES["04_creation_and_removal"]["detail"] = (
    "Means across 10 seeds over the final 50 years."
)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def prepare_output(directory, source, expected_hash):
    directory.mkdir(parents=True, exist_ok=True)
    provenance = directory / "provenance.json"
    previous = json.loads(provenance.read_text()) if provenance.exists() else {}
    prior_hash = previous.get("source_sha256")
    if prior_hash is not None and prior_hash != expected_hash:
        raise ValueError(f"Existing figures have a different source: {directory}")
    for name, expected in previous.get("source_hashes", {}).items():
        path = Path(name)
        if not path.is_file() or file_hash(path) != expected:
            raise ValueError(f"Original figure input changed: {name}")
    # Preserve the original exported figures and provenance before updating them.
    originals = [*directory.glob("*.png"), *directory.glob("*.svg")]
    if provenance.exists():
        originals.append(provenance)
    if originals:
        backup = directory / "before_uncertainty_bars"
        backup.mkdir(exist_ok=True)
        for path in originals:
            destination = backup / path.name
            if not destination.exists():
                shutil.copy2(path, destination)
    return previous | {"source": str(source), "source_sha256": expected_hash}


def compact(value, position=None):
    for divisor, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if abs(value) >= divisor:
            return f"{value / divisor:g}{suffix}"
    return f"{value:g}"


def spread(axis, x, low, high):
    # Draw interval endpoints directly: for a skewed sample, the arithmetic mean
    # need not lie inside its central percentile interval.
    axis.vlines(x, low, high, color="black", linewidth=1.4, zorder=5)
    axis.hlines(
        [low, high], x - 0.075, x + 0.075, color="black", linewidth=1.4, zorder=5
    )


def record_statistics(rows, figure, panel, group, values, central="median"):
    values = np.asarray(values, dtype=float)
    if not np.isfinite(values).all():
        raise ValueError(f"Nonfinite input for {figure}, {panel}, {group}")
    low, median, high = np.quantile(values, [0.1, 0.5, 0.9], method="linear")
    center = median if central == "median" else np.mean(values)
    rows.append(
        dict(
            figure=figure,
            panel=panel,
            growth_years=int(group[0]),
            pmd=float(group[1]),
            n=len(values),
            central_statistic=central,
            central_value=float(center),
            p10=float(low),
            p90=float(high),
            mean=float(np.mean(values)),
            median=float(median),
            sample_std=float(np.std(values, ddof=1)),
        )
    )
    return center, low, high


def finish(fig, directory, stem, title, detail, panels):
    captions = CAPTION_OVERRIDES.get(stem, {})
    fig.suptitle(title, fontsize=19 if panels < 3 else 17, fontweight="bold", y=0.98)
    fig.text(0.5, 0.09, captions.get("detail", detail), ha="center", fontsize=10)
    fig.text(0.5, 0.055, captions.get("spread", SPREAD), ha="center", fontsize=10)
    fig.text(
        0.5, 0.022, captions.get("scope", SCOPE), ha="center", fontsize=9, color="0.3"
    )
    fig.tight_layout(rect=(0.02, 0.15, 0.99, 0.86), w_pad=2.5)
    fig.savefig(directory / f"{stem}.png", dpi=200)
    fig.savefig(directory / f"{stem}.svg")
    plt.close(fig)


def clusters(
    frame,
    directory,
    stem,
    title,
    panels,
    ylabel,
    records,
    reference=None,
    reference_label=None,
):
    fig, axes = plt.subplots(
        1, len(panels), figsize=(12 if len(panels) == 2 else 14, 5.5), squeeze=False
    )
    groups = list(frame.groupby(["growth_years", "pmd"], sort=True))
    for panel_index, ((panel_label, evaluate), axis) in enumerate(zip(panels, axes[0])):
        for x, (group, subset) in enumerate(groups):
            subset = subset.sort_values("seed")
            values = np.asarray(evaluate(subset), dtype=float)
            if (values <= 0).any():
                raise ValueError(
                    "Log-scale population and ratio values must be positive."
                )
            axis.scatter(
                x + np.linspace(-0.16, 0.16, len(values)),
                values,
                s=33,
                facecolor=COLORS[group[0]],
                edgecolor=COLORS[group[0]],
                alpha=0.6,
                zorder=3,
            )
            median, low, high = record_statistics(
                records, stem, panel_label, group, values
            )
            spread(axis, x, low, high)
            axis.hlines(
                median, x - 0.25, x + 0.25, color="black", linewidth=3, zorder=6
            )
        axis.set_yscale("log")
        axis.set_title(panel_label, fontsize=15)
        axis.set_ylabel(ylabel, fontsize=13)
        axis.set_xlabel("Years of launches / PMD compliance", fontsize=13)
        axis.set_xticks(
            range(len(groups)), [f"{g[0]:g} yr\n{g[1]:.0%}" for g, _ in groups]
        )
        axis.tick_params(labelsize=12)
        if len(panels) == 3:
            axis.tick_params(axis="x", labelsize=10)
        axis.set_xlim(-0.5, len(groups) - 0.5)
        axis.axvline(2.5, color="0.75", linewidth=1)
        axis.grid(axis="y", alpha=0.25)
        axis.set_axisbelow(True)
        axis.spines[["top", "right"]].set_visible(False)
        if reference is not None:
            level = reference[panel_index]
            axis.axhline(level, color="0.3", linestyle="--", linewidth=1.6)
            if reference_label:
                axis.text(
                    0.02,
                    0.97,
                    reference_label[panel_index],
                    transform=axis.transAxes,
                    va="top",
                    fontsize=10,
                    bbox=dict(facecolor="white", alpha=0.8, edgecolor="none"),
                )
        formatter = (lambda value, pos: f"{value:g}x") if " / " in ylabel else compact
        axis.yaxis.set_major_formatter(FuncFormatter(formatter))
        axis.yaxis.set_minor_formatter(NullFormatter())
    detail = "Dots: individual seeds. Thick black bars: medians. Capped vertical whiskers: seed spread."
    if reference is not None:
        baseline = (
            "simulated year-zero inventory"
            if "initial" in stem
            else "unchanged population (1x)"
        )
        detail = (
            f"Dots: individual seeds. Thick black bars: medians. Dashed: {baseline}."
        )
    finish(
        fig,
        directory,
        stem,
        title,
        detail,
        len(panels),
    )


def collision_rates(frame, directory, records):
    stem = "03_catastrophic_collision_rates"
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.5))
    for growth, axis in zip((30, 50), axes):
        for x, (pmd, subset) in enumerate(
            frame[frame.growth_years == growth].groupby("pmd", sort=True)
        ):
            subset = subset.sort_values("seed")
            values = subset.late_catastrophic_intact_events / subset.late_window_years
            median, low, high = record_statistics(
                records, stem, f"{growth} launch years", (growth, pmd), values
            )
            axis.scatter(
                x + np.linspace(-0.16, 0.16, len(values)),
                values,
                s=33,
                color=COLORS[growth],
                alpha=0.6,
                zorder=3,
            )
            spread(axis, x, low, high)
            axis.hlines(
                median, x - 0.24, x + 0.24, color="black", linewidth=3, zorder=6
            )
            axis.annotate(
                f"Median {median:.2f}/yr",
                (x, float(np.max(values))),
                xytext=(0, 8),
                textcoords="offset points",
                ha="center",
                fontsize=10,
            )
        axis.set(
            title=f"{growth} years of launches",
            xlabel="PMD compliance",
            ylabel="Catastrophic intact-object collisions / year",
        )
        axis.set_xticks(range(3), ["90%", "95%", "99%"])
        axis.set_xlim(-0.45, 2.45)
        axis.margins(y=0.16)
        axis.grid(axis="y", alpha=0.25)
        axis.spines[["top", "right"]].set_visible(False)
    finish(
        fig,
        directory,
        stem,
        "Collision activity during the final 50 years",
        "Dots: individual seeds. Thick bars: medians. Intact = active or derelict spacecraft. Panel y-scales differ.",
        2,
    )


def process_rates(frame, directory, records):
    stem = "04_creation_and_removal"
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.5))
    for growth, axis in zip((30, 50), axes):
        for x, (pmd, subset) in enumerate(
            frame[frame.growth_years == growth].groupby("pmd", sort=True)
        ):
            duration = subset.late_window_years
            fragmentation = (
                subset["debris_ge_0.1_m_late_fragmentation_net_change"] / duration
            )
            atmosphere = subset["debris_ge_0.1_m_late_atmosphere_net_change"] / duration
            net = subset["debris_ge_0.1_m_late_change_per_year"]
            np.testing.assert_allclose(
                fragmentation + atmosphere, net, rtol=1e-10, atol=1e-10
            )
            for values, offset, color, label in (
                (fragmentation, -0.18, "#287fa7", "Fragmentation net addition"),
                (atmosphere, 0.18, "#ce724c", "Atmospheric removal"),
            ):
                mean, low, high = record_statistics(
                    records, stem, label, (growth, pmd), values, "mean"
                )
                axis.bar(
                    x + offset,
                    mean,
                    0.36,
                    color=color,
                    label=label if x == 0 else None,
                    zorder=2,
                )
                spread(axis, x + offset, low, high)
            mean, low, high = record_statistics(
                records, stem, "Net population change", (growth, pmd), net, "mean"
            )
            spread(axis, x, low, high)
            axis.scatter(
                x,
                mean,
                color="black",
                marker="D",
                s=45,
                label="Net population change" if x == 0 else None,
                zorder=6,
            )
            axis.annotate(
                f"{mean:+,.1f}",
                (x, mean),
                xytext=(8, 5),
                textcoords="offset points",
                fontsize=10,
                bbox=dict(facecolor="white", alpha=0.85, edgecolor="none", pad=1),
            )
        axis.axhline(0, color="0.3", linewidth=1)
        axis.set(
            title=f"{growth} years of launches",
            xlabel="PMD compliance",
            ylabel="Change in debris at least 10 cm / year",
        )
        axis.set_xticks(range(3), ["90%", "95%", "99%"])
        axis.set_axisbelow(True)
        axis.grid(axis="y", alpha=0.25)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0].legend(fontsize=10, loc="upper right")
    finish(
        fig,
        directory,
        stem,
        "Why the large-debris population grows or declines",
        "Means across 10 seeds over the final 50 years; mean contributions add exactly. Panel y-scales differ.",
        2,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--initial-reference-output", type=Path)
    args = parser.parse_args()
    source = args.summary.resolve()
    frame = pd.read_csv(source)
    grouped = frame.groupby(["growth_years", "pmd"])
    if len(frame) != 60 or len(grouped) != 6 or not grouped.size().eq(10).all():
        raise ValueError("Expected the six growth scenarios with ten seeds each.")
    if (
        frame.duplicated(["growth_years", "pmd", "seed"]).any()
        or not frame.nfl_years.eq(100).all()
    ):
        raise ValueError("Duplicate realizations or unexpected follow-up durations.")
    source_hash = file_hash(source)
    output = args.output.resolve()
    provenance = prepare_output(output, source, source_hash)
    records = []
    with plt.rc_context({"font.size": 12, "axes.titlesize": 15, "axes.labelsize": 13}):
        clusters(
            frame,
            output,
            "01_final_populations",
            "Debris remaining after the no-launch century",
            [
                (label, lambda d, t=t: d[f"debris_ge_{t:g}_m"])
                for t, label in zip((0.001, 0.1), (SIZE_LABELS[0], SIZE_LABELS[2]))
            ],
            "Debris objects at the end (log scale)",
            records,
        )
        clusters(
            frame,
            output,
            "02_post_launch_growth",
            "Does debris grow after launches stop?",
            [
                (label, lambda d, t=t: d[f"debris_ge_{t:g}_m_nfl_growth_factor"])
                for t, label in zip(THRESHOLDS, SIZE_LABELS)
            ],
            "Final count / count at launch cessation",
            records,
            reference=[1, 1, 1],
        )
        collision_rates(frame, output, records)
        process_rates(frame, output, records)
        if args.initial_reference_output:
            initial_output = args.initial_reference_output.resolve()
            initial_provenance = prepare_output(initial_output, source, source_hash)
            initial_rows = [
                pd.read_csv(
                    path, nrows=1, usecols=[f"debris_ge_{t:g}_m" for t in THRESHOLDS]
                ).iloc[0]
                for path in sorted(source.parent.glob("*/environment.csv"))
            ]
            if len(initial_rows) != len(frame):
                raise ValueError("Missing initial population rows.")
            initial = initial_rows[0]
            np.testing.assert_array_equal(
                np.stack(initial_rows), np.tile(initial.to_numpy(), (len(frame), 1))
            )
            clusters(
                frame,
                initial_output,
                "01_final_populations_with_initial_reference",
                "Final debris population compared with the model initial condition",
                [
                    (label, lambda d, t=t: d[f"debris_ge_{t:g}_m"])
                    for t, label in zip((0.001, 0.1), (SIZE_LABELS[0], SIZE_LABELS[2]))
                ],
                "Final debris population (log scale)",
                records,
                reference=[initial["debris_ge_0.001_m"], initial["debris_ge_0.1_m"]],
                reference_label=[
                    f"Model initial state: {initial[f'debris_ge_{t:g}_m']:,.0f}"
                    for t in (0.001, 0.1)
                ],
            )
            clusters(
                frame,
                initial_output,
                "05_final_population_relative_to_initial",
                "How large is the future debris population relative to the starting environment?",
                [
                    (
                        f"{label}\nInitial: {initial[f'debris_ge_{t:g}_m']:,.0f}",
                        lambda d, t=t: (
                            d[f"debris_ge_{t:g}_m"] / initial[f"debris_ge_{t:g}_m"]
                        ),
                    )
                    for t, label in zip(THRESHOLDS, SIZE_LABELS)
                ],
                "Final count / model initial count (log scale)",
                records,
                reference=[1, 1, 1],
            )
            initial_provenance["uncertainty_bars"] = dict(
                definition=SPREAD,
                quantiles=[0.1, 0.9],
                method="linear",
                center="median",
                initial_reference="Common simulated year-zero input; no seed-spread uncertainty assigned.",
            )
            json_write(initial_output / "provenance.json", initial_provenance)
    provenance.setdefault("definitions", {})["population_figures"] = (
        "All individual seeds; thick black bars are medians; capped vertical whiskers span the empirical 10th–90th percentiles."
    )
    provenance["definitions"]["flux_figure"] = (
        "Arithmetic means of signed net contributions; whiskers span empirical 10th–90th seed percentiles for each process and net change."
    )
    provenance["uncertainty_bars"] = dict(
        quantiles=[0.1, 0.9],
        method="linear",
        realizations_per_condition=10,
        meaning="Run-to-run spread, not a confidence interval for a mean or median.",
        script=str(Path(__file__).resolve()),
        script_sha256=file_hash(Path(__file__)),
    )
    json_write(output / "provenance.json", provenance)
    stats = pd.DataFrame(records)
    stats.to_csv(output / "uncertainty_summary.csv", index=False)
    if args.initial_reference_output:
        stats[
            stats.figure.isin(
                [
                    "01_final_populations_with_initial_reference",
                    "05_final_population_relative_to_initial",
                ]
            )
        ].to_csv(args.initial_reference_output / "uncertainty_summary.csv", index=False)
    print(
        f"Updated {stats.figure.nunique()} figures (PNG and SVG); verified {len(stats)} group intervals from all 60 runs."
    )


if __name__ == "__main__":
    main()
