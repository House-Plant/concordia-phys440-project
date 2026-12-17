"""Compare a standalone pySSEM reference with existing research ensembles."""

import hashlib
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import LogFormatterSciNotation, SymmetricalLogLocator

from tools.validation.pyssem import YEAR, write_json


def source_history(path, minimum_length, selected_shells=None):
    """Read only recorder population fields; size columns are cumulative below."""
    if selected_shells is None:
        frame = pd.read_csv(
            path / "environment.csv",
            usecols=[
                "year",
                "active_count",
                "derelict_count",
                f"debris_ge_{minimum_length:g}_m",
            ],
        )
        frame["inactive_count"] = (
            frame.derelict_count + frame[f"debris_ge_{minimum_length:g}_m"]
        )
    else:
        below = f"debris_under_{minimum_length:g}_m"
        fields = [
            "time_s",
            "shell_index",
            "active_count",
            "derelict_count",
            "debris_count",
        ]
        if minimum_length > 0.001:
            fields.append(below)
        frame = pd.read_csv(path / "simulation.csv", usecols=fields)
        frame = frame[frame.shell_index.isin(selected_shells)].copy()
        frame["inactive_count"] = frame.derelict_count + frame.debris_count
        if minimum_length > 0.001:
            frame["inactive_count"] -= frame[below]
        frame = frame.groupby("time_s", as_index=False)[
            ["active_count", "inactive_count"]
        ].sum()
        frame["year"] = frame.time_s / YEAR
    return frame.sort_values("year")[["year", "active_count", "inactive_count"]]


def ensemble_comparison(reference, histories):
    """Interpolate endpoint snapshots for display; no pass/fail accuracy claim."""
    times = reference.year.to_numpy()
    result = {"year": times}
    for metric in ("active_count", "inactive_count"):
        samples = []
        for history in histories:
            if (
                history.year.iloc[0] > times[0] + 1e-9
                or history.year.iloc[-1] < times[-1] - 1e-9
            ):
                raise ValueError(
                    "Research trajectory does not cover the reference horizon."
                )
            if history.year.duplicated().any():
                raise ValueError("Duplicate times in research trajectory.")
            samples.append(np.interp(times, history.year, history[metric]))
        samples = np.stack(samples)
        mean = samples.mean(axis=0)
        result.update(
            {
                f"{metric}_reference": reference[metric].to_numpy(),
                f"{metric}_mean": mean,
                f"{metric}_std": samples.std(axis=0, ddof=1)
                if len(samples) > 1
                else np.full(len(times), np.nan),
                f"{metric}_p10": np.quantile(samples, 0.1, axis=0),
                f"{metric}_p90": np.quantile(samples, 0.9, axis=0),
                f"{metric}_difference": reference[metric].to_numpy() - mean,
            }
        )
    result["realizations"] = len(histories)
    return pd.DataFrame(result)


def compare_scenario(directory, group, altitudes=(350, 550, 1200), half_width=50):
    if not group["cases"]:
        return
    variants = defaultdict(list)
    for case in group["cases"]:
        variants[case["metadata"].get("variant", "baseline")].append(case)
    import json

    metadata = json.loads((directory / "metadata.json").read_text())
    minimum = metadata["minimum_length_m"]
    core = group["metadata"]["core_config"]
    edges = np.asarray(core["shell_edges_m"]) / 1000
    mids = (edges[:-1] + edges[1:]) / 2
    reference_shells = pd.read_csv(
        directory / "simulation.csv",
        usecols=["year", "shell", "active_count", "inactive_count"],
    )
    regions = [("global", "All simulated altitudes", None)]
    for altitude in altitudes:
        lower, upper = altitude - half_width, altitude + half_width
        selected = np.flatnonzero((mids >= lower) & (mids < upper))
        if not len(selected):
            raise ValueError(f"No shells within [{lower}, {upper}) km.")
        if edges[selected[0]] < lower or edges[selected[-1] + 1] > upper:
            raise ValueError(
                "Requested region cuts through saved shells; choose aligned bounds."
            )
        regions.append(
            (f"altitude_{altitude:g}km", f"{lower:g}–{upper:g} km", selected)
        )
    for variant, cases in variants.items():
        seeds = [case["metadata"]["seed"] for case in cases]
        if len(set(seeds)) != len(seeds):
            raise ValueError(
                f"Duplicate seeds in {variant} ensemble; select one suite per replicate."
            )
        destination = directory / "comparisons" / variant
        destination.mkdir(parents=True, exist_ok=True)
        summary = []
        for name, label, selected in regions:
            ref = reference_shells
            if selected is not None:
                ref = ref[ref.shell.isin(selected)]
            ref = ref.groupby("year", as_index=False)[
                ["active_count", "inactive_count"]
            ].sum()
            histories = [
                source_history(Path(case["path"]), minimum, selected) for case in cases
            ]
            comparison = ensemble_comparison(ref, histories)
            comparison.to_csv(destination / f"{name}.csv", index=False)
            fig, axes = plt.subplots(1, 2, figsize=(11, 4), constrained_layout=True)
            for metric, axis, title in zip(
                ("active_count", "inactive_count"),
                axes,
                ("Active satellites", "Inactive objects: debris + derelicts"),
            ):
                axis.fill_between(
                    comparison.year,
                    comparison[f"{metric}_p10"],
                    comparison[f"{metric}_p90"],
                    color="#4483b2",
                    alpha=0.2,
                    label="Realizations: 10th–90th percentile",
                )
                axis.plot(
                    comparison.year,
                    comparison[f"{metric}_mean"],
                    color="#226494",
                    label="Stochastic mean",
                )
                axis.plot(
                    comparison.year,
                    comparison[f"{metric}_reference"],
                    color="#c4572c",
                    label="pySSEM reference",
                )
                axis.axvline(
                    group["metadata"]["growth_years"], color="0.55", ls=":", lw=1
                )
                axis.set(title=title, xlabel="Years", ylabel="Object count")
                if metric == "inactive_count":
                    axis.set_yscale("symlog", linthresh=1)
                    axis.yaxis.set_major_locator(
                        SymmetricalLogLocator(base=10, linthresh=1, subs=[1, 2, 5])
                    )
                    axis.yaxis.set_major_formatter(
                        LogFormatterSciNotation(
                            labelOnlyBase=False,
                            minor_thresholds=(float("inf"), float("inf")),
                        )
                    )
                    lower = min(
                        comparison[f"{metric}_reference"].min(),
                        comparison[f"{metric}_p10"].min(),
                    )
                    upper = max(
                        comparison[f"{metric}_reference"].max(),
                        comparison[f"{metric}_p90"].max(),
                    )
                    axis.set_ylim(max(0, lower * 0.8), max(1, upper * 1.25))
                    axis.set_ylabel("Object count (log scale above 1)")
                else:
                    axis.ticklabel_format(axis="y", style="sci", scilimits=(-3, 5))
                axis.grid(alpha=0.2)
                last = comparison.iloc[-1]
                summary.append(
                    dict(
                        region=name,
                        metric=metric,
                        year=float(last.year),
                        realizations=len(cases),
                        reference=float(last[f"{metric}_reference"]),
                        stochastic_mean=float(last[f"{metric}_mean"]),
                        difference=float(last[f"{metric}_difference"]),
                    )
                )
            axes[0].legend(fontsize=8)
            fig.suptitle(
                f"{label} | {len(cases)} realizations | reference cutoff {minimum:g} m"
                + (
                    f" | shared start: year {metadata['comparison_start_year']:g}"
                    if metadata.get("comparison_start_year", 0) > 0
                    else ""
                )
            )
            fig.savefig(destination / f"{name}.png", dpi=160)
            plt.close(fig)
        write_json(
            destination / "summary.json",
            dict(
                seeds=seeds,
                variant=variant,
                endpoints=summary,
                comparison_sha256=hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                initialization_protocol=metadata.get("initialization", {}).get(
                    "protocol", "original_initial_environment"
                ),
                comparison_start_year=metadata.get("comparison_start_year", 0),
                notes=[
                    "Bands show realization spread, not a confidence interval for the mean.",
                    "Population snapshots are linearly interpolated onto reference output times.",
                    "Inactive includes the native PMD receiver, which also receives breakup fragments.",
                    "See reference metadata for model differences; no automatic accuracy verdict is assigned.",
                ],
            ),
        )
