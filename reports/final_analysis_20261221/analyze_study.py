"""Regenerate publication figures, data tables and study notes from saved runs."""

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.text import Text
from matplotlib.ticker import FuncFormatter, NullFormatter

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
DATA = ROOT / "results/final_analysis_20261221"
ARCHIVE = ROOT / "results/experiments/growth_1796258060810452000"
FIG = HERE / "figures"
TABLE = HERE / "tables"
SLIDE_MODE = False
YEAR = 365.25 * 86400
THRESHOLDS = (0.001, 0.01, 0.1)
SIZES = ("≥1 mm", "≥1 cm", "≥10 cm")
COLORS = {0.9: "#a12746", 0.95: "#246999", 0.99: "#25805d"}
plt.rcParams.update(
    {
        "font.size": 12,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.dpi": 130,
        "savefig.dpi": 220,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    }
)


def save(fig, name):
    FIG.mkdir(exist_ok=True)
    if SLIDE_MODE:
        # Put the statistical caption in editable slide text and enlarge labels
        # before laying out the figure at presentation scale.
        for item in list(fig.texts):
            if item is not getattr(fig, "_suptitle", None):
                item.remove()
        for item in fig.findobj(Text):
            item.set_fontsize(max(18, item.get_fontsize()))
        if name == "06_regional_growth":
            fig.subplots_adjust(
                left=0.22, right=0.82, top=0.84, bottom=0.05, wspace=0.3
            )
        else:
            top = (
                0.77
                if name in ("03_large_debris_budget", "16_pyssem_endpoints")
                else 0.91
            )
            fig.tight_layout(rect=(0.015, 0.025, 0.99, top), w_pad=2.4)
    else:
        for item in fig.findobj(Text):
            if item not in fig.texts:
                item.set_fontsize(max(12, item.get_fontsize()))
        if name != "06_regional_growth":
            top = (
                0.77
                if name in ("03_large_debris_budget", "16_pyssem_endpoints")
                else 0.91
            )
            fig.tight_layout(rect=(0.015, 0.065, 0.99, top), w_pad=2.4)
    for suffix in ("png", "pdf") if SLIDE_MODE else ("png", "pdf", "svg"):
        fig.savefig(FIG / f"{name}.{suffix}", bbox_inches="tight")
    plt.close(fig)


def fmt(value):
    if pd.isna(value):
        return "—"
    if abs(value) >= 1e9:
        return f"{value / 1e9:.3g}B"
    if abs(value) >= 1e6:
        return f"{value / 1e6:.3g}M"
    if abs(value) >= 1e3:
        return f"{value / 1e3:.3g}k"
    return f"{value:.3g}"


def wilson(k, n):
    z = 1.959963984540054
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    e = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, min(p, c - e)), min(1, max(p, c + e))


def md_table(frame):
    # Avoid an optional tabulate dependency in the project environment.
    cols = list(frame.columns)
    lines = [
        "| " + " | ".join(map(str, cols)) + " |",
        "| " + " | ".join("---" for _ in cols) + " |",
    ]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(str(x) for x in row) + " |")
    return "\n".join(lines)


def baseline_metrics():
    rows = []
    histories = {}
    mass_rows = []
    pair_rows = []
    for path in sorted(ARCHIVE.glob("*/summary.json")):
        summary = json.loads(path.read_text())[0]
        env = pd.read_csv(path.parent / "environment.csv")
        g = summary["growth_years"]
        end = summary["end_year"]
        late = env.loc[(env.year > max(g, end - 50)) & (env.year <= end)]
        cut = env.loc[np.isclose(env.year, g)].iloc[-1]
        last = env.iloc[-1]
        histories[g, summary["pmd"], summary["seed"]] = env
        summary["source_directory"] = str(path.parent.relative_to(ROOT))
        for threshold in THRESHOLDS:
            key = f"debris_ge_{threshold:g}_m"
            summary[f"{key}_cutoff"] = int(cut[key])
            summary[f"{key}_grew_century"] = bool(last[key] > cut[key])
            summary[f"{key}_grew_late"] = bool(
                summary[f"{key}_late_change_per_year"] > 0
            )
        masscols = [f"{p}_mass_kg" for p in ("active", "derelict", "debris")]
        residuals = []
        for p in ("active", "derelict", "debris"):
            observed = env[f"{p}_mass_kg"] - env.iloc[0][f"{p}_mass_kg"]
            budget = sum(
                env[f"{process}_delta_{p}_mass_kg"].cumsum()
                for process in ("sourcesink", "fragmentation", "atmosphere")
            )
            residuals.append(float((observed - budget).abs().max()))
        mass_rows.append(
            dict(
                growth_years=g,
                pmd=summary["pmd"],
                seed=summary["seed"],
                maximum_mass_ledger_residual_kg=max(residuals),
                fragmentation_net_tracked_mass_kg=sum(
                    env[f"fragmentation_delta_{p}_mass_kg"].sum()
                    for p in ("active", "derelict", "debris")
                ),
                final_total_mass_kg=last[masscols].sum(),
                skipped_events=env.skipped_events.sum(),
                scheduled_events=env.collision_events.sum(),
                attempted_fragmentation_events=env.collisions.sum(),
                processed_events=env[
                    [
                        c
                        for c in env
                        if c.endswith("_events")
                        and c.startswith(("catastrophic_", "noncatastrophic_"))
                        and c != "catastrophic_intact_events"
                    ]
                ]
                .sum()
                .sum(),
                final_millimetre_fraction=last["debris_0.001_to_0.01_m_count"]
                / last["debris_ge_0.001_m"],
            )
        )
        for key in env.columns:
            if (
                key.startswith(("catastrophic_", "noncatastrophic_"))
                and key.endswith("_events")
                and key != "catastrophic_intact_events"
            ):
                pair_rows.append(
                    dict(
                        growth_years=g,
                        pmd=summary["pmd"],
                        seed=summary["seed"],
                        channel=key,
                        late_events_per_year=late[key].sum() / 50,
                    )
                )
        rows.append(summary)
    frame = pd.DataFrame(rows)
    frame.to_csv(TABLE / "baseline_per_run.csv", index=False)
    pd.DataFrame(mass_rows).to_csv(
        TABLE / "baseline_mass_and_event_checks.csv", index=False
    )
    pd.DataFrame(pair_rows).to_csv(
        TABLE / "baseline_collision_channels.csv", index=False
    )
    aggregate = []
    for (g, p), group in frame.groupby(["growth_years", "pmd"]):
        for threshold in THRESHOLDS:
            key = f"debris_ge_{threshold:g}_m"
            factors = group[f"{key}_nfl_growth_factor"]
            k = int(group[f"{key}_grew_century"].sum())
            lo, hi = wilson(k, len(group))
            row = dict(
                growth_years=g,
                pmd=p,
                threshold_m=threshold,
                n=len(group),
                final_mean=group[key].mean(),
                final_median=group[key].median(),
                final_p10=group[key].quantile(0.1),
                final_p90=group[key].quantile(0.9),
                factor_median=factors.median(),
                factor_p10=factors.quantile(0.1),
                factor_p90=factors.quantile(0.9),
                growing_century=k,
                century_wilson95_low=lo,
                century_wilson95_high=hi,
                growing_late=int(group[f"{key}_grew_late"].sum()),
                late_net_mean_per_year=group[f"{key}_late_change_per_year"].mean(),
                late_fragmentation_net_mean_per_year=group[
                    f"{key}_late_fragmentation_net_change"
                ].mean()
                / 50,
                late_atmosphere_net_mean_per_year=group[
                    f"{key}_late_atmosphere_net_change"
                ].mean()
                / 50,
                late_catastrophic_intact_median_per_year=group.late_catastrophic_intact_events.median()
                / 50,
            )
            aggregate.append(row)
    agg = pd.DataFrame(aggregate)
    agg.to_csv(TABLE / "baseline_ensemble_statistics.csv", index=False)
    return frame, agg, histories, pd.DataFrame(mass_rows), pd.DataFrame(pair_rows)


def plot_baseline(frame, agg, histories, pairs):
    fig, axes = plt.subplots(3, 2, figsize=(11, 9), sharex="col")
    for col, g in enumerate((30, 50)):
        grid = np.unique(np.r_[np.arange(g + 101), g, g + 50, g + 100])
        for row, (threshold, label) in enumerate(zip(THRESHOLDS, SIZES)):
            ax = axes[row, col]
            key = f"debris_ge_{threshold:g}_m"
            for p in COLORS:
                values = np.array(
                    [
                        np.interp(grid, e.year, e[key])
                        for (gg, pp, s), e in histories.items()
                        if gg == g and pp == p
                    ]
                )
                ax.plot(
                    grid,
                    np.median(values, axis=0),
                    color=COLORS[p],
                    label=f"{p:.0%} PMD",
                )
                ax.fill_between(
                    grid,
                    *np.quantile(values, [0.1, 0.9], axis=0),
                    color=COLORS[p],
                    alpha=0.16,
                )
            ax.axvline(g, color=".35", ls="--", lw=1)
            ax.set_yscale("log")
            ax.grid(alpha=0.18)
            ax.set_ylabel(f"Debris {label} (objects)")
            if row == 0:
                ax.set_title(f"{g} years linear launches, then 100 without")
            if row == 2:
                ax.set_xlabel("Elapsed simulation year")
    axes[0, 0].legend(fontsize=9)
    fig.suptitle(
        "PMD reduces debris growth; the prior launch history changes the outcome",
        fontsize=14,
    )
    fig.text(
        0.5,
        0.005,
        "Median and 10th–90th seed percentiles; 10 realizations per condition. Dashed lines: launch cessation.",
        ha="center",
        fontsize=9,
    )
    fig.tight_layout(rect=(0, 0.025, 1, 0.96))
    save(fig, "01_population_histories")
    fig, axes = plt.subplots(1, 3, figsize=(12, 4))
    for ax, t, label in zip(axes, THRESHOLDS, SIZES):
        sub = agg[agg.threshold_m == t]
        for gi, g in enumerate((30, 50)):
            d = sub[sub.growth_years == g]
            x = np.arange(3) + (gi - 0.5) * 0.17
            ax.errorbar(
                x,
                d.factor_median,
                yerr=[d.factor_median - d.factor_p10, d.factor_p90 - d.factor_median],
                fmt="o",
                capsize=3,
                color=("#256b9c", "#be642f")[gi],
                label=f"{g} yr",
            )
        ax.axhline(1, color=".3", ls="--")
        ax.set_yscale("log")
        ax.set_xticks(range(3), ["90%", "95%", "99%"])
        ax.set_xlabel("PMD success")
        ax.set_title(label)
        ax.grid(alpha=0.15)
    axes[0].set_ylabel("Final / population at launch cessation")
    axes[0].legend(fontsize=9, loc="upper right")
    fig.suptitle("A century after launches stop")
    fig.tight_layout()
    save(fig, "02_post_launch_growth")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    d = agg[agg.threshold_m == 0.1]
    for ax, g in zip(axes, (30, 50)):
        sub = d[d.growth_years == g]
        x = np.arange(3)
        ax.bar(
            x - 0.15,
            sub.late_fragmentation_net_mean_per_year,
            width=0.3,
            color="#3682a6",
            label="Fragmentation net",
        )
        ax.bar(
            x + 0.15,
            sub.late_atmosphere_net_mean_per_year,
            width=0.3,
            color="#cf7950",
            label="Atmospheric removal",
        )
        ax.scatter(
            x,
            sub.late_net_mean_per_year,
            marker="D",
            color="black",
            label="Net change",
            zorder=3,
        )
        for index, pmd in enumerate(sub.pmd):
            seeds = frame[(frame.growth_years == g) & np.isclose(frame.pmd, pmd)]
            for shift, column, divisor in (
                (-0.15, "debris_ge_0.1_m_late_fragmentation_net_change", 50),
                (0.15, "debris_ge_0.1_m_late_atmosphere_net_change", 50),
                (0, "debris_ge_0.1_m_late_change_per_year", 1),
            ):
                low, high = np.quantile(seeds[column] / divisor, [0.1, 0.9])
                location = index + shift
                ax.vlines(location, low, high, color=".2", lw=1, zorder=4)
                ax.hlines(
                    [low, high],
                    location - 0.035,
                    location + 0.035,
                    color=".2",
                    lw=1,
                    zorder=4,
                )
        ax.axhline(0, color=".3", lw=0.8)
        ax.set_title(f"{g} launch years")
        ax.set_xticks(x, ["90%", "95%", "99%"])
        ax.set_xlabel("PMD success")
    axes[0].set_ylabel("Objects / year")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.91),
        ncol=3,
        frameon=False,
        fontsize=10,
    )
    fig.suptitle("Late ≥10 cm debris balance (final 50 years; means)")
    fig.text(
        0.5,
        0.005,
        "Whiskers: 10th–90th seed percentiles, not confidence intervals for the mean; ten seeds per condition.",
        ha="center",
        fontsize=8,
    )
    fig.tight_layout()
    save(fig, "03_large_debris_budget")
    fig, ax = plt.subplots(figsize=(8, 4))
    for gi, g in enumerate((30, 50)):
        sub = d[d.growth_years == g]
        x = np.arange(3) + (gi - 0.5) * 0.15
        p = sub.growing_century / sub.n
        ax.errorbar(
            x,
            p,
            yerr=[p - sub.century_wilson95_low, sub.century_wilson95_high - p],
            fmt="o",
            capsize=4,
            label=f"{g} launch years",
        )
    ax.set_xticks(range(3), ["90%", "95%", "99%"])
    ax.set_xlabel("PMD success")
    ax.set_ylabel("Fraction with century net growth")
    ax.set_ylim(-0.05, 1.05)
    ax.legend()
    ax.grid(alpha=0.15)
    ax.set_title("Finite-horizon growth frequency for debris ≥10 cm")
    fig.text(
        0.5,
        -0.01,
        "95% Wilson intervals for a binomial growth proxy; not a permanent-cascade probability or a physical-input uncertainty band.",
        ha="center",
        fontsize=8,
    )
    fig.tight_layout()
    save(fig, "04_growth_frequency")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for ax, g in zip(axes, (30, 50)):
        data = (
            pairs[(pairs.growth_years == g) & (pairs.pmd == 0.9)]
            .groupby("channel")
            .late_events_per_year.median()
            .sort_values()
        )
        labels = [
            v.replace("catastrophic_", "cat. ")
            .replace("noncat. ", "noncat. ")
            .replace("_events", "")
            .replace("_", "–")
            for v in data.index
        ]
        nonzero = data > 0
        ax.barh(np.array(labels)[nonzero], data[nonzero], color="#4c7894")
        ax.set_xscale("log")
        ax.set_title(f"{g} launch years; 90% PMD")
        ax.set_xlabel("Median events per year (final 50 years)")
    fig.suptitle(
        "All collision events and intact-object catastrophes measure different things"
    )
    fig.tight_layout()
    save(fig, "05_collision_channels")


def regional_metrics(force=False):
    cache = TABLE / "regional_per_run.csv"
    if cache.exists() and not force:
        return pd.read_csv(cache)
    rows = []
    columns = [
        "time_s",
        "shell_index",
        "active_count",
        "derelict_count",
        "debris_count",
        "debris_under_0.01_m",
        "debris_under_0.1_m",
    ]
    for path in sorted(ARCHIVE.glob("*/metadata.json")):
        meta = json.loads(path.read_text())
        g = meta["growth_years"]
        end = g + 100
        data = pd.read_csv(path.parent / "simulation.csv", usecols=columns)
        edges = np.asarray(meta["core_config"]["shell_edges_m"])
        for low, high in ((300, 400), (500, 600), (1100, 1300)):
            shells = np.flatnonzero(
                (edges[:-1] >= low * 1000) & (edges[1:] <= high * 1000)
            )
            sub = (
                data[data.shell_index.isin(shells)]
                .groupby("time_s")
                .sum(numeric_only=True)
            )
            start = sub.loc[g * YEAR]
            last = sub.loc[end * YEAR]
            late = sub.loc[(end - 50) * YEAR]
            for threshold in THRESHOLDS:

                def evaluate(row):
                    return (
                        row.debris_count
                        if threshold == 0.001
                        else row.debris_count - row[f"debris_under_{threshold:g}_m"]
                    )

                a, b, c = map(evaluate, (start, last, late))
                rows.append(
                    dict(
                        growth_years=g,
                        pmd=meta["pmd"],
                        seed=meta["seed"],
                        region=f"{low}–{high} km",
                        threshold_m=threshold,
                        cutoff=a,
                        final=b,
                        century_factor=b / a if a else np.nan,
                        late_change_per_year=(b - c) / 50,
                        final_active=last.active_count,
                        final_derelict=last.derelict_count,
                    )
                )
    result = pd.DataFrame(rows)
    result.to_csv(cache, index=False)
    return result


def plot_regions(frame):
    fig, axes = plt.subplots(1, 3, figsize=(12, 5), sharey=True)
    subset = frame[frame.threshold_m == 0.1]
    groups = [(g, p) for g in (30, 50) for p in (0.9, 0.95, 0.99)]
    regions = ["300–400 km", "500–600 km", "1100–1300 km"]
    values = np.array(
        [
            [
                np.nanmedian(
                    subset.loc[
                        (subset.growth_years == g)
                        & (subset.pmd == p)
                        & (subset.region == r),
                        "century_factor",
                    ]
                )
                for g, p in groups
            ]
            for r in regions
        ]
    )
    vmax = max(1, np.max(np.abs(np.log10(np.maximum(values, 1e-5)))))
    for i, (ax, label) in enumerate(zip(axes, regions)):
        image = ax.imshow(
            np.log10(np.maximum(values[i, :, None], 1e-5)),
            cmap="RdBu_r",
            vmin=-vmax,
            vmax=vmax,
            aspect="auto",
        )
        ax.set_title(label)
        ax.set_xticks([])
        ax.set_yticks(range(6), [f"{g} yr / {p:.0%} PMD" for g, p in groups])
        for j, value in enumerate(values[i]):
            ax.text(
                0,
                j,
                f"{value:.2f}×",
                ha="center",
                va="center",
                color="white"
                if abs(np.log10(max(value, 1e-5))) > 0.55 * vmax
                else "black",
                fontsize=12,
            )
    fig.suptitle("Regional ≥10 cm debris: median final / launch-cutoff inventory")
    fig.text(
        0.5,
        0.005,
        "10 seeds; complete shells. Regional transport and initial/launch populations differ; these are not controlled altitude experiments.",
        ha="center",
        fontsize=8,
    )
    fig.subplots_adjust(left=0.16, right=0.84, top=0.85, bottom=0.06, wspace=0.22)
    color_axis = fig.add_axes([0.88, 0.22, 0.018, 0.52])
    fig.colorbar(image, cax=color_axis, label="log₁₀ growth factor")
    save(fig, "06_regional_growth")
    return values


def new_results(baseline):
    new = pd.DataFrame(
        [
            json.loads(p.read_text())
            | dict(source_directory=str(p.parent.relative_to(ROOT)))
            for p in sorted((DATA / "cases").glob("*/summary.json"))
        ]
    )
    if new.empty:
        return new, pd.DataFrame()
    new.to_csv(TABLE / "new_runs.csv", index=False)
    numerical_statistics = []
    for variant, d in new[new.suite == "numerics"].groupby("variant"):
        reference = baseline[
            (baseline.growth_years == 50)
            & np.isclose(baseline.pmd, 0.9)
            & baseline.seed.isin(d.seed)
        ]
        for threshold in THRESHOLDS:
            key = f"debris_ge_{threshold:g}_m"
            numerical_statistics.append(
                dict(
                    variant=variant,
                    threshold_m=threshold,
                    n=len(d),
                    final_mean=d[key].mean(),
                    final_median=d[key].median(),
                    final_min=d[key].min(),
                    final_max=d[key].max(),
                    matched_baseline_median=reference[key].median(),
                    median_over_matched_baseline_median=d[key].median()
                    / reference[key].median(),
                )
            )
    pd.DataFrame(numerical_statistics).to_csv(
        TABLE / "numerical_ensemble_statistics.csv", index=False
    )
    ratios = []
    for _, row in new.iterrows():
        if row.suite in ("continuous", "no_launch"):
            continue
        selected = baseline[
            (baseline.growth_years == row.growth_years)
            & np.isclose(baseline.pmd, row.pmd)
            & (baseline.seed == row.seed)
        ]
        if len(selected) != 1:
            continue
        reference = selected.iloc[0]
        rec = {
            key: row[key] for key in ("suite", "variant", "seed", "growth_years", "pmd")
        }
        for key in [f"debris_ge_{t:g}_m" for t in THRESHOLDS] + [
            "late_catastrophic_intact_events",
            "late_collision_events",
        ]:
            rec[f"{key}_ratio"] = (
                row[key] / reference[key] if reference[key] else np.nan
            )
        ratios.append(rec)
    ratios = pd.DataFrame(ratios)
    ratios.to_csv(TABLE / "sensitivity_ratios.csv", index=False)
    plots = [
        ("numerics", "Numerical controls", "07_numerical_sensitivity"),
        ("physics", "Physical assumptions", "08_physical_sensitivity"),
        ("grid", "Discretization controls", "09_grid_sensitivity"),
        ("launch", "Alternative launch projections", "10_launch_sensitivity"),
    ]
    if SLIDE_MODE:
        plots[1:2] = [
            ("physics_a", "Physical screens (1/2)", "08_physical_sensitivity_a"),
            ("physics_b", "Physical screens (2/2)", "08_physical_sensitivity_b"),
        ]
    for suite, title, stem in plots:
        actual_suite = "physics" if suite.startswith("physics") else suite
        sub = ratios[ratios.suite == actual_suite]
        if sub.empty:
            continue
        variants = list(sub.variant.unique())
        if suite == "physics_a":
            variants = variants[:6]
        elif suite == "physics_b":
            variants = variants[6:]
        if not variants:
            continue
        fig, axes = plt.subplots(
            1, 3, figsize=(12, max(3.8, 0.38 * len(variants) + 1.6)), sharey=True
        )
        for ax, t, size in zip(axes, THRESHOLDS, SIZES):
            for i, v in enumerate(variants):
                values = sub.loc[
                    sub.variant == v, f"debris_ge_{t:g}_m_ratio"
                ].to_numpy()
                ax.scatter(
                    values,
                    np.full(len(values), i) + np.linspace(-0.1, 0.1, len(values)),
                    s=32,
                    color="#9a2d48",
                    alpha=0.85,
                )
                ax.plot([np.min(values), np.max(values)], [i, i], color="#9a2d48", lw=1)
            ax.axvline(1, color=".3", ls="--")
            ax.set_xscale("log")
            ax.set_yticks(range(len(variants)), [v.replace("_", " ") for v in variants])
            ax.set_title(size)
            ax.set_xlabel("Final / baseline")
            ax.grid(axis="x", alpha=0.2)
            ax.set_ylim(-0.55, len(variants) - 0.45)
            low, high = ax.get_xlim()
            candidates = 10.0 ** np.arange(-6, 7)
            ticks = candidates[(candidates >= low) & (candidates <= high)]
            if len(ticks) < 2:
                extra = [value for value in (low, high) if value <= 0.8 or value >= 2]
                ticks = np.unique(np.r_[ticks, extra, 1.0])
            if len(ticks) > 4:
                ticks = ticks[
                    np.unique(np.round(np.linspace(0, len(ticks) - 1, 4)).astype(int))
                ]
            ax.set_xticks(ticks, [f"{v:.2g}×" for v in ticks])
            ax.xaxis.set_minor_formatter(NullFormatter())
        fig.suptitle(f"{title}: 50 launch years + 100 without, 90% PMD")
        note = "Each dot is one seed. Shared seed labels do not preserve random paths after controls change. Ranges are not confidence intervals."
        if actual_suite == "physics":
            note = "One seed per setting (42); its baseline is the largest of 10. Screens do not estimate ensemble effects or physical uncertainty."
        elif suite in ("grid", "launch"):
            note = "One seed per setting (42). Different closures or forcing change random paths; ratios are screening results, not ensemble effects."
        fig.text(0.5, 0.005, note, ha="center", fontsize=8)
        fig.tight_layout(rect=(0, 0.03, 1, 0.94))
        save(fig, stem)
    return new, ratios


def plot_numerical_histories(new, histories):
    if new.empty:
        return
    numerical = new[new.suite == "numerics"]
    if numerical.empty:
        return
    groups = {
        "baseline (same 3 seeds)": [
            env
            for (g, p, seed), env in histories.items()
            if g == 50 and p == 0.9 and seed in (42, 43, 44)
        ]
    }
    for variant in ("half_timestep", "quarter_timestep", "tight_leap"):
        paths = numerical.loc[numerical.variant == variant, "source_directory"]
        if len(paths):
            groups[variant.replace("_", " ")] = [
                pd.read_csv(ROOT / path / "environment.csv") for path in paths
            ]
    colors = ["#555555", "#246999", "#c47a22", "#25805d"]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.3))
    grid = np.arange(151)
    for ax, threshold, label in zip(axes, THRESHOLDS, SIZES):
        key = f"debris_ge_{threshold:g}_m"
        for (name, envs), color in zip(groups.items(), colors):
            values = np.array([np.interp(grid, env.year, env[key]) for env in envs])
            ax.plot(
                grid,
                np.median(values, axis=0),
                color=color,
                label=f"{name}, n={len(envs)}",
            )
            ax.fill_between(
                grid,
                np.min(values, axis=0),
                np.max(values, axis=0),
                color=color,
                alpha=0.12,
            )
        ax.set_yscale("log")
        ax.set_title(label)
        ax.set_xlabel("Elapsed year")
        ax.axvline(50, color=".4", ls="--")
        ax.grid(alpha=0.15)
    axes[0].set_ylabel("Debris population (objects)")
    axes[0].legend(fontsize=7)
    fig.suptitle(
        "Refinement changes trajectories; three seeds give a limited view of the distribution"
    )
    fig.text(
        0.5,
        0.005,
        "Lines: medians; shading: full observed range, not confidence intervals. Annual interpolation is used only to draw trajectories.",
        ha="center",
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.025, 1, 0.96))
    save(fig, "13_numerical_histories")


def plot_speed_histories(new, histories):
    if new.empty:
        return
    selected = new[
        (new.suite == "physics") & new.variant.isin(["speed_8kms", "speed_12kms"])
    ]
    if len(selected) < 2:
        return
    envs = {"10 km/s baseline": histories[50, 0.9, 42]}
    for _, row in selected.iterrows():
        envs[row.variant.replace("speed_", "").replace("kms", " km/s")] = pd.read_csv(
            ROOT / row.source_directory / "environment.csv"
        )
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.4))
    for label, env in envs.items():
        axes[0].plot(env.year, env["debris_ge_0.001_m"], label=label)
        axes[1].plot(env.year, env["debris_ge_0.1_m"], label=label)
        axes[2].plot(
            env.year,
            env[["active_mass_kg", "derelict_mass_kg", "debris_mass_kg"]].sum(axis=1),
            label=label,
        )
    for ax, title in zip(
        axes,
        ["Debris ≥1 mm (objects)", "Debris ≥10 cm (objects)", "All tracked mass (kg)"],
    ):
        ax.set_yscale("log")
        ax.axvline(50, color=".4", ls="--")
        ax.set_title(title)
        ax.set_xlabel("Elapsed year")
        ax.grid(alpha=0.15)
    axes[0].legend(fontsize=8)
    fig.suptitle(
        "More small fragments can coexist with late depletion of large objects"
    )
    fig.text(
        0.5,
        0.005,
        "Single seed (42) per speed: illustrative paths, not ensemble response curves. Expected launches/PMD settings are shared; launches stop at year 50.",
        ha="center",
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.025, 1, 0.96))
    save(fig, "15_speed_histories")


def plot_continuous_history(new):
    if new.empty:
        return
    selected = new[new.suite == "continuous"]
    if selected.empty:
        return
    env = pd.read_csv(ROOT / selected.iloc[0].source_directory / "environment.csv")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    for column, label in (
        ("active_count", "Active satellites"),
        ("derelict_count", "Derelict satellites"),
        ("debris_ge_0.001_m", "Debris ≥1 mm"),
    ):
        axes[0].plot(env.year, env[column], label=label)
    axes[0].set_ylabel("Population (objects)")
    axes[0].set_title("Population histories")
    axes[1].plot(env.year, env.collision_events.cumsum(), label="All scheduled")
    axes[1].plot(
        env.year,
        env.catastrophic_intact_events.cumsum(),
        label="Intact catastrophes",
    )
    axes[1].set_ylabel("Cumulative events")
    axes[1].set_title("Collision histories")
    for ax in axes:
        ax.set_yscale("log")
        ax.set_xlabel("Elapsed simulation year")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.15)
    fig.suptitle("200 years of constant launches: 4,400 payloads/yr, 90% PMD, seed 42")
    fig.text(
        0.5,
        0.005,
        "One full-backend realization; annual snapshots. Launches continue throughout. This does not estimate a universal onset time.",
        ha="center",
        fontsize=8,
    )
    fig.tight_layout()
    save(fig, "17_continuous_history")


def analytic_drag():
    mu = 3.986004418e14
    radius = 6371000.0
    cd = 2.2
    alts = np.array([225, 350, 550, 1200])
    ratios = np.sqrt(np.array([0.001, 0.01, 0.1, 1]) * np.array([0.01, 0.1, 1, 10]))
    dt_values = [62500, 31250, 15625]
    rows = []
    for h in alts:
        density = 2.789e-10 * (200 / h) ** 7.235
        for am in ratios:
            speed = cd * am * density * np.sqrt(mu * (radius + h * 1000))
            for dt in dt_values:
                x = speed * dt / 50000
                rows.append(
                    dict(
                        altitude_km=h,
                        area_to_mass_m2_per_kg=am,
                        dt_s=dt,
                        shell_crossing_parameter=x,
                        transition_probability=-np.expm1(-x),
                        mean_discrete_speed_over_continuous=-np.expm1(-x) / x,
                        nominal_shell_residence_years=50000 / speed / YEAR,
                    )
                )
    frame = pd.DataFrame(rows)
    frame.to_csv(TABLE / "analytic_drag_discretization.csv", index=False)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    x = np.geomspace(0.0001, 100, 400)
    axes[0].semilogx(x, -np.expm1(-x) / x, color="#9a2d48")
    axes[0].axhline(0.95, color=".4", ls="--")
    axes[0].set_xlabel("x = |dh/dt| Δt / shell width")
    axes[0].set_ylabel("Mean numerical / prescribed decay speed")
    axes[0].set_ylim(0, 1.05)
    axes[0].grid(alpha=0.2)
    for am in ratios:
        sub = frame[
            (frame.dt_s == 62500) & np.isclose(frame.area_to_mass_m2_per_kg, am)
        ]
        axes[1].plot(
            sub.altitude_km,
            sub.mean_discrete_speed_over_continuous,
            "o-",
            label=f"A/m={am:.4g} m²/kg",
        )
    axes[1].set_xlabel("Altitude (km)")
    axes[1].set_ylabel("Mean numerical / prescribed speed")
    axes[1].set_ylim(0, 1.05)
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.2)
    fig.suptitle("One-shell-per-step transport systematically slows fast decay")
    fig.tight_layout()
    save(fig, "11_drag_discretization")
    return frame


def reference_comparison(baseline):
    source = (
        ROOT
        / "results/pyssem/growth60_1796263819566185000_comparison_20261203/comparison_summary.csv"
    )
    reference = pd.read_csv(source)
    reference["source_csv"] = str(source.relative_to(ROOT))
    reference["fresh_reference_reproduced"] = (
        reference.growth_years == 50
    ) & np.isclose(reference.pmd, 0.9)
    reference.to_csv(TABLE / "pyssem_reference_comparisons.csv", index=False)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, g in zip(axes, (30, 50)):
        for index, pmd in enumerate((0.9, 0.95, 0.99)):
            group = baseline[
                (baseline.growth_years == g) & np.isclose(baseline.pmd, pmd)
            ]
            values = group["debris_ge_0.001_m"] + group.derelict_count
            low, high = np.quantile(values, [0.1, 0.9])
            ax.vlines(index - 0.06, low, high, color="#246999", lw=2)
            ax.scatter(
                index - 0.06,
                values.mean(),
                color="#246999",
                label="Full-backend mean (10 seeds)" if index == 0 else None,
            )
            row = reference[
                (reference.growth_years == g) & np.isclose(reference.pmd, pmd)
            ].iloc[0]
            ax.scatter(
                index + 0.06,
                row.inactive_pyssem,
                color="#bc5e36",
                marker="s",
                label="Native pySSEM reference" if index == 0 else None,
            )
        ax.set_yscale("log")
        ax.set_xticks(range(3), ["90%", "95%", "99%"])
        ax.set_xlabel("PMD success")
        ax.set_title(f"{g} launch years; endpoint {g + 100}")
        ax.axhline(reference.initial_inactive.iloc[0], color=".4", ls="--", lw=1)
        ax.grid(alpha=0.15)
    axes[0].set_ylabel("Inactive objects (count)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.91),
        ncol=2,
        frameon=False,
        fontsize=10,
    )
    fig.suptitle("Inactive objects: derelicts + debris ≥1 mm; model definitions differ")
    fig.text(
        0.5,
        0.005,
        "Whiskers: 10th–90th realization percentiles. Native references retain their own equations; the 50-year/90% reference was independently reproduced.",
        ha="center",
        fontsize=8,
    )
    fig.tight_layout()
    save(fig, "16_pyssem_endpoints")


def report(baseline, agg, mass, regions, new, ratios):
    reference_tolerance_note = ""
    reference_runs = []
    for label, folder, tolerance in (
        ("nominal", "pyssem_fresh", 1e-6),
        ("tighter", "pyssem_tight", 1e-7),
    ):
        for path in (DATA / folder).glob("*/summary.json"):
            value = json.loads(path.read_text())
            reference_runs.append(
                dict(
                    label=label,
                    rtol=tolerance,
                    atol=tolerance,
                    inactive_count=value["inactive_count"],
                    source=str(path.relative_to(ROOT)),
                )
            )
    if len(reference_runs) == 2:
        pd.DataFrame(reference_runs).to_csv(
            TABLE / "native_reference_tolerance_check.csv", index=False
        )
        change = abs(
            reference_runs[1]["inactive_count"] - reference_runs[0]["inactive_count"]
        )
        relative = change / reference_runs[0]["inactive_count"]
        reference_tolerance_note = f"A second native solve tightens both relative and absolute BDF tolerances from 1e-6 to 1e-7 with the same calibration table. The inactive endpoint changes by {change:.3g} objects ({relative:.3g} relative). The large model gap persists under this tested tolerance change; this check does not validate either physical closure."
    large = agg[agg.threshold_m == 0.1]
    main = pd.DataFrame(
        {
            "Launch years": large.growth_years.astype(int),
            "PMD": large.pmd.map(lambda x: f"{x:.0%}"),
            "≥10 cm growth factor (median)": large.factor_median.map(
                lambda x: f"{x:.2f}"
            ),
            "Century-growing / 10": large.growing_century.map(lambda x: f"{x}/10"),
            "Late-growing / 10": large.growing_late.map(lambda x: f"{x}/10"),
            "Late net objects/yr (mean)": large.late_net_mean_per_year.map(
                lambda x: f"{x:+.1f}"
            ),
            "Intact catastrophes/yr (median)": large.late_catastrophic_intact_median_per_year.map(
                lambda x: f"{x:.2f}"
            ),
        }
    )
    main.to_csv(TABLE / "report_main_table.csv", index=False)
    regional_summary = (
        regions.groupby(["growth_years", "pmd", "region", "threshold_m"])
        .agg(
            n=("seed", "size"),
            median_factor=("century_factor", "median"),
            mean_late_change_per_year=("late_change_per_year", "mean"),
            growing_century=("century_factor", lambda v: int((v > 1).sum())),
        )
        .reset_index()
    )
    regional_summary.to_csv(TABLE / "regional_ensemble_statistics.csv", index=False)
    mathnotes = """Use N(t_c+100)/N(t_c) for century net growth and [N(t_f)−N(t_f−50)]/50 for the late net rate. They describe different periods and can have opposite signs. The rate of catastrophic intact-object collisions counts events involving an active or derelict spacecraft; it does not count all debris–debris collisions or the number of spacecraft destroyed. Net fragmentation inventory change includes production, destruction and rebinning; it is not gross fragment yield."""
    numerical_alert = ""
    if not new.empty:
        half = new[(new.suite == "numerics") & (new.variant == "half_timestep")]
        if len(half):
            ref = baseline[
                (baseline.growth_years == 50)
                & np.isclose(baseline.pmd, 0.9)
                & baseline.seed.isin(half.seed)
            ]
            numerical_alert = f"""## Priority finding: baseline magnitudes are not numerically established

With {len(half)} completed half-timestep realizations, the median final ≥1 mm inventory is {fmt(half["debris_ge_0.001_m"].median())}, compared with {fmt(ref["debris_ge_0.001_m"].median())} for the same baseline seed set. The ≥10 cm medians are {fmt(half["debris_ge_0.1_m"].median())} and {fmt(ref["debris_ge_0.1_m"].median())}. These are sizeable changes, and the tested ensembles are small. The evidence does **not** establish convergence of the production settings. Present baseline magnitudes as conditional numerical outputs. A successful regression suite checks intended code behavior; it does not establish trajectory convergence or physical validity. Quarter-timestep, leap and calibration comparisons below help distinguish which controls matter but do not identify a unique cause automatically.

"""
        quarter = new[(new.suite == "numerics") & (new.variant == "quarter_timestep")]
        if len(quarter):
            numerical_alert += f"The quarter-timestep group (n={len(quarter)}) has median {fmt(quarter['debris_ge_0.001_m'].median())}, mean {fmt(quarter['debris_ge_0.001_m'].mean())}, and observed range {fmt(quarter['debris_ge_0.001_m'].min())}–{fmt(quarter['debris_ge_0.001_m'].max())} above 1 mm. Its outlying trajectories matter: compare means and the full range as well as medians. Refinement is not consistently monotonic across seeds, so the observed changes are not a calibrated numerical-error estimate.\n\n"
    text = f"""# Results and discussion working dossier

All stochastic results use the fully optimized production backend. Existing simulation source, report and slides were left unchanged. The stock checkout cannot import physical.py because its NumPy import is missing. The study-only launcher executes the unchanged file with `np` supplied; all settings remain inherited. See `launch.py`, the regression logs, and `archive_audit.json` in the data directory.

{numerical_alert}

## Main result: disposal and prior launch history

{md_table(main)}

This table uses the verified historical 60-run full-backend ensemble: ten seeds per setting, 30 or 50 years of linear launches followed by 100 years without launches. New runs separately reproduce baseline cases and test sensitivities. Archive and new numerical variants are not pooled into a larger baseline sample. Seeds reused across scenarios are not additional independent realizations within a scenario.

The archived experiment protocol explicitly stops at years 50, 100 and 150 in the long-growth condition, so that the late analysis window has an exact boundary. Its seed-42 endpoint is 23.35 billion ≥1 mm debris. The handoff's 20.82-billion timing state was generated by the separate ablation protocol, which runs to 50 and then directly to 150. The additional partial step at year 100 changes the seeded random path. These endpoints should retain their distinct protocol labels; all six new seed-42 reproductions match the archived experiment endpoints exactly.

The central result is a strong scenario dependence. Raising PMD reduces collision activity and large-debris growth. The 30-year/99% condition has century net decline in all ten realizations, while all three 50-year conditions have century net growth in every realization. A century decrease is not proof of permanent stability. In particular, century and final-50-year signs differ in some realizations.

{mathnotes}

## Frequency is not a critical cascade threshold

The outcome indicator here is finite-horizon net growth, which is already used in the presentation. It is an exploratory diagnostic, not a newly claimed preregistered runaway definition. With 10/10 growing, a 95% Wilson interval is {wilson(10, 10)[0]:.3f}–1.000; with 0/10 it is 0.000–{wilson(0, 10)[1]:.3f}. Ten runs cannot establish a zero or unit probability. No altitude-specific 50% Kessler threshold follows from these six whole-domain scenarios. Additional compliance levels around a demonstrated transition, larger ensembles and an explicit persistent-growth criterion would be required.

## Size resolution and mechanism

Figures 01–03 keep ≥1 mm, ≥1 cm and ≥10 cm populations separate. For the archived ensemble, final 1–10 mm fragments account for {mass.final_millimetre_fraction.min():.2%}–{mass.final_millimetre_fraction.max():.2%} of debris counts. Hence the billion-object headline is primarily a small-fragment count. It should never be compared directly with a literature count restricted to ≥10 cm. The final-50-year fragmentation–atmosphere budget is positive in five of six condition means for ≥10 cm debris. This supports collision-driven accumulation within these scenarios, without showing an unlimited asymptotic runaway.

## Numerical sensitivities

New variants change one numerical control at a time in the 50+100-year, 90% PMD setting. The driver tests half/quarter maximum timestep, half leap exposure, twice the response samples, twice response resolution and a second response calibration seed. Controls inherit the full backend; this study does not switch to the individual or experimental pair-loop backend. Table `sensitivity_ratios.csv` gives each run's ratio to the same-seed archived baseline. Figure 07 shows realization-level comparisons. A shared seed does not make trajectories identical after random-number consumption changes.

At this generation, {0 if new.empty else int((new.suite == "numerics").sum())} numerical sensitivity runs are complete. Three-seed numerical groups are diagnostics with low power; large overlap, a small observed difference, or a failed significance test cannot establish convergence. Response calibration is fixed across simulation seeds, so the response-seed test is essential and cannot be replaced by adding trajectory seeds. See the final numerical table below for the actually completed controls.

## Physical and grid sensitivities

Density ×0.5/×2, encounter speed 8/12 km/s, lifetime 5/30 years, maximum active–inactive avoidance 95%/100%, initial small background ×0.5/×2, omitted debris–debris collisions and omitted active disabling are deliberately broad screening scenarios. These ranges are analyst choices rather than calibrated confidence ranges. Each physical screen uses one seed and can identify influential assumptions; it cannot estimate an ensemble effect or rank physical uncertainties reliably. Collision-channel omissions are mechanism controls, not proposed physical corrections.

The physical screens use seed 42, whose baseline final ≥1 mm population is the largest of the ten baseline realizations (23.35 billion). Ratios against this particular realization can therefore make reductions look especially large. Changing a physical input also changes later random-number consumption. Do not infer a monotonic ensemble response or causal effect size from a single screening ratio; the full baseline range is relevant context, and follow-up physical ensembles are needed.

Shell widths of 25/100 km and half-year age cells test discretization separately. Changing shell width also changes within-shell mixing and the histogram representation of catalogue/launch traffic; the difference is not a pure integration-error estimate. Length and area-to-mass resolution are not refined in this batch, and no claim of grid convergence across those dimensions is supported.

Within a debris cell, the geometric length sets collision geometry and disabling, the upper length edge sets the parent-size cap, and tracked pooled mean masses determine collision energy. These distinct representatives are closure assumptions for an unresolved distribution. The shell/age refinements do not validate that length/mass/A/M closure or the physical breakup law across the small-impact regime.

## Altitude dependence

Figure 06 and `regional_per_run.csv` cover 300–400, 500–600 and 1100–1300 km with complete shells. The high-altitude window is intentionally 200 km wide so it remains compatible with the 100 km grid sensitivity. It differs from the original 1150–1250 km pySSEM comparison window. These regional measurements retain unequal initial and launch populations, plus downward transport. A comparison of these regions therefore does not isolate altitude as a causal variable or establish a critical PMD at each altitude.

The ≥10 cm condition medians decline in both lower windows for every baseline setting but grow in the 1100–1300 km window. In the 30-year/99% condition, the high-window median factor is 1.11 despite the whole-domain median factor of 0.779. Whole-LEO decline can therefore hide regional growth. In the 50-year/99% condition, the high-window median factor is 2.38. These are ratios within each run summarized across seeds, not ratios of ensemble-mean inventories.

## Atmospheric discretization

The implemented transfer probability is p=1−exp(−x), x=|dh/dt|Δt/Δh. Allowing at most one downward shell crossing per step gives mean speed Δh·p/Δt, so the ratio to prescribed decay speed is (1−exp(−x))/x < 1. Figure 11 and `analytic_drag_discretization.csv` quantify this deterministic bias. It is largest for rapid low-altitude/high-A/M decay. Density changes also alter active-spacecraft drag because station-keeping is absent; an observed count reduction under denser atmosphere cannot be assigned solely to debris removal.

At the default cap and A/M=3.162 m²/kg, this speed ratio is 0.406 at 350 km, 0.959 at 550 km and 0.99984 at 1200 km under the prescribed density law. Thus this transport bias is real but does not by itself explain the large high-altitude trajectory sensitivity. No single cause has been isolated by these comparisons.

At fixed timestep, halving shell width doubles x. Spatial refinement can therefore increase the one-shell-per-step transport bias unless the timestep is also reduced. Density changes also change x. The one-at-a-time shell/density tests do not replace a joint timestep–shell-width study or a test of interactions between physical inputs and numerical settings.

## The forcing is a launch projection, not today's constant rate

The fitted initial source is 4,400 payloads/year and the linear slope is 998.5 payloads/year². The rate reaches 34,355/year after 30 years and 54,325/year after 50. Expected cumulative payloads are 581,325 and 1,468,125 respectively; a constant source would deploy 132,000 and 220,000. Therefore extending the launch phase also exposes the system to a much larger launch rate. Figure 12 and `launch_drivers.csv` show the constant, linear and saturating alternatives. These are extrapolation scenarios, not forecasts.

## Independent pySSEM comparison

The independently rerun 50+100-year, 90% reference ends with 28,395,089.9 inactive objects, reproducing the saved native reference. The ten-seed full-backend mean is 8,789,701,661.5 inactive objects, a factor 309.55. This discrepancy remains a model-definition and numerical question; it is not evidence that stochasticity alone causes a 310-fold effect. Fixed-age versus exponential retirement, length/A/M versus native mass species, collision-removal conventions, crater erosion, cloud mass correction, disabling and the representation of drag differ. Shared-cutoff comparisons eliminate an initial total-population mismatch but still collapse ages, within-shell A/M and mass distributions into the native representation. The models do not start from identical complete dynamical states.

The relevant mean-rate identities are E[N_A N_B] = E[N_A]E[N_B] + Cov(N_A,N_B) and E[N(N−1)] = E[N]² − E[N] + Var(N). They explain how a deterministic mean-field closure can differ from a stochastic mean. Evaluating their contribution would require resolved joint-population moments and matched rate/breakup definitions; the identities alone do not quantify the observed discrepancy.

{reference_tolerance_note}

The saved six-condition mean/native ratios are 4.46, 2.30 and 1.55 after 30 launch years, and 309.55, 26.57 and 6.77 after 50, in ascending PMD order. Those six comparisons are exported in `pyssem_reference_comparisons.csv`; only the 50-year/90% setting was independently rerun here, with the additional tolerance check described above.

The cited MOCAT paper explicitly considers small-fragment and no-future-launch scenarios, but it is not a statement that this project's implementation reproduces MOCAT-MC. [Jang and Linares (2024)](https://arxiv.org/abs/2408.15025).

## Mass accounting and processed events

Across the 60 baseline runs, the maximum observational mass-ledger residual is {mass.maximum_mass_ledger_residual_kg.max():.6g} kg. Skipped scheduled events total {int(mass.skipped_events.sum()):,}. Scheduled and processed collision counts {"agree in every run" if np.array_equal(mass.scheduled_events.to_numpy(), mass.processed_events.to_numpy()) else "do not agree in every run; inspect the event-check table"}. This verifies the recorded bookkeeping, not physical exactness. The per-cloud mass-correction algorithm conserves represented mass in expectation; stochastic integer rounding can leave a nonzero net fragmentation mass change. `baseline_mass_and_event_checks.csv` reports that signed quantity separately.

The raw fragmentation `collisions` tally counts attempted/dispatched events, including skipped ones. Actual processed events are the sum of catastrophic and noncatastrophic pair classifications. The 12 km/s screen skipped one event out of 51,525,807,163 scheduled events; its processed classification total is therefore one smaller even though `collisions` equals the scheduled tally. The final new-run checks explicitly verify scheduled = processed + skipped, rather than treating the attempted tally as proof that every event was processed.

## Interpreting the LEGEND slide

The graphic comes from a study completed in 2012 and published in 2014, not a matching validation experiment. Its future runs repeat 2004–2011 traffic, use 8-year missions, a 25-year disposal rule, no collision avoidance, and collisions only among objects ≥10 cm. It reports 100-realization averages over a 200-year projection. Agreement that high PMD can leave residual growth is qualitative; neither its magnitude nor a universal threshold transfers to our 30/50-year launch-cessation experiments. The slide should cite Liou (2014), identifying the study year separately. [NASA report](https://ntrs.nasa.gov/citations/20150003819).

## What the evidence supports

The model produces a clear PMD and launch-history dependence, size-dependent accumulation and a measurable late production–removal imbalance. The report can discuss these as conditional simulation findings. It cannot yet offer an empirically validated forecast, a universal compliance requirement, a precise cascade probability, an altitude-dependent 50% threshold or an explanation of the pySSEM discrepancy isolated to one cause.

A distributional individual/tau/full backend comparison and the historical experimental pair-loop discrepancy are not resolved by this full-backend sensitivity batch. The older roughly threefold no-tau slowdown was measured over 100 matched steps at one evolved year-150 state. New concurrent, instrumented timings are operational costs and should not be used to replace that measurement or claim universal speed ratios.

## Completed sensitivity table

"""
    if not ratios.empty:
        records = []
        for (suite, v), d in ratios[ratios.suite != "growth"].groupby(
            ["suite", "variant"], sort=False
        ):
            records.append(
                {
                    "Suite": suite,
                    "Variant": v,
                    "n": len(d),
                    "≥1 mm median ratio": f"{d['debris_ge_0.001_m_ratio'].median():.3g}",
                    "≥10 cm median ratio": f"{d['debris_ge_0.1_m_ratio'].median():.3g}",
                    "≥10 cm ratio range": f"{d['debris_ge_0.1_m_ratio'].min():.3g}–{d['debris_ge_0.1_m_ratio'].max():.3g}",
                }
            )
        text += md_table(pd.DataFrame(records)) + "\n"
    if not new.empty:
        speed_case = new[(new.suite == "physics") & (new.variant == "speed_12kms")]
        if len(speed_case):
            d = speed_case.iloc[0]
            text += f"\n## Illustrative speed mechanism screen\n\nAt 12 km/s, the seed-42 screen ends with {fmt(d['debris_ge_0.001_m'])} debris ≥1 mm and {int(d['debris_ge_0.1_m']):,} debris ≥10 cm. The latter population changes at {d['debris_ge_0.1_m_late_change_per_year']:+.1f} objects/year over the final 50 years. Figure 15 shows the corresponding count and tracked-mass histories. This is a single stochastic path: it illustrates the distinction between small-fragment amplification and large-object depletion, without estimating a monotonic ensemble speed response. Encounter speed changes both collision frequency and impact energy/classification.\n"
        controls = []
        for path in sorted((DATA / "cases").glob("no_launch_*/environment.csv")):
            summary_path = path.parent / "summary.json"
            if not summary_path.exists():
                continue
            info = json.loads(summary_path.read_text())
            env = pd.read_csv(path)
            for endpoint in (130, 150):
                observation = env[np.isclose(env.year, endpoint)]
                if observation.empty:
                    continue
                last = observation.iloc[-1]
                for threshold in THRESHOLDS:
                    key = f"debris_ge_{threshold:g}_m"
                    controls.append(
                        dict(
                            seed=info["seed"],
                            end_year=endpoint,
                            threshold_m=threshold,
                            final_count=int(last[key]),
                            final_over_initial=last[key] / env.iloc[0][key],
                        )
                    )
        if controls:
            control_frame = pd.DataFrame(controls)
            control_frame.to_csv(TABLE / "no_launch_observations.csv", index=False)
            text += "\n## No-launch control\n\nNo launches occur from initialization; PMD is 90%. The same trajectories are observed at years 130 and 150, which are correlated observations rather than separate seeds.\n\n"
            control_summary = (
                control_frame.groupby(["end_year", "threshold_m"])
                .agg(
                    n=("seed", "size"),
                    median_final=("final_count", "median"),
                    median_final_over_initial=("final_over_initial", "median"),
                )
                .reset_index()
            )
            text += md_table(control_summary.round(4)) + "\n"
        continuous = new[new.suite == "continuous"]
        if len(continuous):
            d = continuous.iloc[0]
            text += f"\n## Illustrative continuous-source run\n\nA single 200-year constant-launch realization (seed {int(d.seed)}, 90% PMD, 4,400 payloads/year throughout) ends with {int(d.active_count):,} active satellites, {int(d.derelict_count):,} derelicts, {int(d['debris_ge_0.001_m']):,} debris ≥1 mm and {int(d['debris_ge_0.1_m']):,} debris ≥10 cm. This is an illustration, not an ensemble onset-time estimate. Its final-50-year collision count is {int(d.late_collision_events):,}; there was no launch cessation, and NFL growth factors are deliberately absent.\n"
    (HERE / "results_and_discussion.md").write_text(text)
    sections = r"""% Suggested content; not inserted into the user's report.
% Graphic path is relative to the current report's directory. Load graphicx.
\providecommand{\studyfigpath}{../final_analysis_20261221/figures}
\subsection{Post-launch debris evolution}
We compared 30 and 50 years of linear launches followed by 100 years without
launches, with post-mission disposal success fractions of 0.90, 0.95 and 0.99.
Each baseline condition comprises ten independent realizations. All simulations
used the fully optimized production backend and the same physical inputs.
Disposal success was retained after launch cessation. Populations above 1 mm,
1 cm and 10 cm were analysed separately.

For debris at least 10 cm, all ten realizations grew over the no-launch century
after 50 years of launches, including the 99\% disposal condition. After 30
years of launches, the numbers with century net growth were 10/10, 9/10 and
0/10 at 90\%, 95\% and 99\% disposal respectively. Mean net change over the
final 50 years was positive in five of the six conditions. A century net decline
does not establish long-term stability: the century and late-window signs are
different statistics and sometimes differ for the same realization.

\begin{figure}[htbp]
\centering\includegraphics[width=\textwidth]{\studyfigpath/01_population_histories.pdf}
\caption{Population histories by minimum debris length. Solid curves show
ensemble medians and bands show 10th--90th realization percentiles, with ten
seeds per condition. These bands do not include physical-input uncertainty.}
\end{figure}

\subsection{Interpretation and limitations}
Most debris objects are millimetre-scale fragments; the total count above 1 mm
cannot be directly compared with a literature result restricted to objects
above 10 cm. The signed fragmentation and atmospheric inventory budgets show
whether net production exceeds removal over a specified window. Fragmentation
net addition includes both production and consumption and is distinct from gross
fragment yield. Catastrophic intact-object collision rates count events involving
at least one active or derelict spacecraft, rather than all collisions.

The observed frequency of finite-horizon growth is not a permanent-cascade
probability. With ten realizations, 10/10 and 0/10 correspond to 95\% Wilson
intervals of approximately [0.722,1] and [0,0.278], respectively. These six
whole-domain settings do not determine an altitude-dependent 50\% threshold.
The regional populations also inherit different launch and initial inventories,
so their comparison does not isolate altitude alone.

The native pySSEM reference and the stochastic simulation use different retirement,
population-mapping, damage and breakup closures. Their large late-time discrepancy
cannot be assigned to stochastic feedback without additional controlled matching.
The fully optimized implementation also introduces tau-leaping and aggregate
breakup approximations. Numerical and physical sensitivity results must therefore
be reported alongside, rather than inferred from, the baseline seed spread.

The physical screening runs use only one realization per parameter value and
do not estimate ensemble effects. The length and area-to-mass grids and a matched
individual-event-versus-production ensemble are not refined or validated by
these controls.
"""
    if not new.empty and len(new[new.suite == "numerics"]):

        def texnum(value):
            if value == 0:
                return "0"
            power = int(np.floor(np.log10(abs(value))))
            return rf"${value / 10**power:.3g}\times10^{{{power}}}$"

        sections += r"""
\subsection{Numerical sensitivity}
The maximum timestep was halved and quartered independently, and the leap
exposure, response-calibration sample count, response resolution and calibration
seed were varied separately. The physical scenario remained 50 years of linear
launches, then 100 years without, with 90\% disposal. Each completed numerical
condition uses three trajectory seeds. The outcomes do not demonstrate
trajectory convergence. Shared seed labels do not produce a continuously
coupled random path after timestep or algorithm controls change.

\begin{table}[htbp]\centering\small
\begin{tabular}{lrrr}\hline
Control & $n$ & Median debris $\geq1$ mm & Median debris $\geq10$ cm \\\hline
"""
        reference = baseline[
            (baseline.growth_years == 50)
            & np.isclose(baseline.pmd, 0.9)
            & baseline.seed.isin([42, 43, 44])
        ]
        sections += f"Baseline & 3 & {texnum(reference['debris_ge_0.001_m'].median())} & {texnum(reference['debris_ge_0.1_m'].median())} \\\\\n"
        for variant, d in new[new.suite == "numerics"].groupby("variant"):
            sections += f"{variant.replace('_', ' ')} & {len(d)} & {texnum(d['debris_ge_0.001_m'].median())} & {texnum(d['debris_ge_0.1_m'].median())} \\\\\n"
        sections += r"""\hline\end{tabular}
\caption{Numerical sensitivity endpoints. Small ensembles and large stochastic
spread limit error estimation; these medians are not a convergence proof.}
\end{table}

The physical sensitivity runs vary density, encounter speed, planned lifetime,
maximum avoidance, initial small-fragment inventory and selected collision/damage
mechanisms. They use one realization per setting and are screening controls,
rather than estimates of ensemble effects. Their seed-42 baseline is an extreme
realization of the ten-seed baseline population. Shell and age-grid controls
also change the represented population closures. Length/A/M refinement and a
matched individual-event-versus-production ensemble remain unresolved.
"""
    (HERE / "suggested_report_sections.tex").write_text(sections)
    return main


def main():
    global FIG, SLIDE_MODE
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-regions", action="store_true")
    parser.add_argument(
        "--slides",
        action="store_true",
        help="Export larger labels and split physical screens for the supplementary deck",
    )
    args = parser.parse_args()
    if args.slides:
        SLIDE_MODE = True
        FIG = HERE / "slide_figures"
    FIG.mkdir(exist_ok=True)
    TABLE.mkdir(exist_ok=True)
    baseline, agg, histories, mass, pairs = baseline_metrics()
    plot_baseline(baseline, agg, histories, pairs)
    regions = regional_metrics(args.refresh_regions)
    plot_regions(regions)
    new, ratios = new_results(baseline)
    plot_numerical_histories(new, histories)
    plot_speed_histories(new, histories)
    plot_continuous_history(new)
    analytic_drag()
    reference_comparison(baseline)
    main_table = report(baseline, agg, mass, regions, new, ratios)
    manifest = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [
            ARCHIVE / "summary.csv",
            *sorted(ARCHIVE.glob("*/environment.csv")),
            *sorted(ARCHIVE.glob("*/simulation.csv")),
            *sorted(ARCHIVE.glob("*/metadata.json")),
            *sorted((DATA / "cases").glob("*/summary.json")),
            *sorted((DATA / "cases").glob("*/environment.csv")),
            *sorted((DATA / "cases").glob("*/metadata.json")),
            *sorted((DATA / "pyssem_fresh").glob("*/summary.json")),
            *sorted((DATA / "pyssem_tight").glob("*/summary.json")),
            ROOT
            / "results/pyssem/growth60_1796263819566185000_comparison_20261203/comparison_summary.csv",
            *sorted(HERE.glob("*.py")),
        ]
    }
    provenance_path = (
        FIG / "provenance.json" if SLIDE_MODE else HERE / "analysis_provenance.json"
    )
    provenance_path.write_text(
        json.dumps(
            dict(
                baseline_runs=len(baseline), new_runs=len(new), source_sha256=manifest
            ),
            indent=2,
        )
        + "\n"
    )
    print(main_table.to_string(index=False))
    print(
        f"Saved {len(list(FIG.glob('*.pdf')))} figures; {len(new)} new completed runs"
    )


if __name__ == "__main__":
    main()
