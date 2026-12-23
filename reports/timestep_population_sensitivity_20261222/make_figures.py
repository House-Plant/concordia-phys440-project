"""Plot saved timestep-refinement experiments without changing simulation code."""

import hashlib
import json
import zipfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INPUT = ROOT / "reports/convergence_equivalence_20261222/data"
SOURCE = HERE / "source"
DATA = HERE / "data"
THRESHOLDS = [
    (0.001, "1 mm", 1e9, "billions"),
    (0.01, "1 cm", 1e6, "millions"),
    (0.1, "10 cm", 1e3, "thousands"),
]
CAPS = [62500.0, 15625.0]
BOOTSTRAPS = 20000
rng = np.random.default_rng(2026122207)
plt.rcParams.update(
    {
        "font.family": "serif",
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def mean_interval(values):
    samples = values[rng.integers(len(values), size=(BOOTSTRAPS, len(values)))].mean(
        axis=1
    )
    lo, hi = np.quantile(samples, [0.025, 0.975])
    return float(values.mean()), float(lo), float(hi)


full = pd.read_csv(INPUT / "full_raw.csv")
full = full[full["mode"] == "individual"].copy()
common = sorted(
    set.intersection(*(set(full.loc[full.cap_s == cap, "seed"]) for cap in CAPS))
)
assert common == list(range(20000, 20008))
full = full[full.seed.isin(common) & full.cap_s.isin(CAPS)].sort_values(
    ["cap_s", "seed"]
)
assert len(full) == 16 and full.leaped_collisions.eq(0).all()
assert full.end_year.eq(150).all() and full.pmd.eq(0.9).all()
assert full.groupby("cap_s").seed.nunique().eq(8).all()
columns = ["seed", "cap_s", "end_year", "growth_years", "nfl_years", "pmd"]
columns += [f"debris_ge_{length:g}_m" for length, *_ in THRESHOLDS]
full[columns].to_csv(DATA / "full_run_endpoints.csv", index=False)
rows = []
fig, axes = plt.subplots(1, 3, figsize=(10.2, 3.65), layout="constrained")
for ax, (length, label, scale, unit) in zip(axes, THRESHOLDS):
    means, lows, highs = [], [], []
    for cap in CAPS:
        values = (
            full.loc[full.cap_s == cap]
            .sort_values("seed")[f"debris_ge_{length:g}_m"]
            .to_numpy(float)
        )
        mean, lo, hi = mean_interval(values)
        rows.append(
            dict(
                maximum_timestep_s=int(cap),
                minimum_length_m=length,
                n=len(values),
                mean_count=mean,
                ci95_low=lo,
                ci95_high=hi,
                median_count=float(np.median(values)),
                minimum_count=float(values.min()),
                maximum_count=float(values.max()),
            )
        )
        means.append(mean / scale)
        lows.append(lo / scale)
        highs.append(hi / scale)
        jitter = np.linspace(-0.065, 0.065, len(values))
        ax.scatter(
            cap * 2**jitter,
            values / scale,
            s=25,
            color="#277ca4",
            alpha=0.65,
            edgecolor="white",
            linewidth=0.4,
            zorder=3,
        )
    ax.plot(CAPS, means, color=".55", linestyle=":", linewidth=1, zorder=2)
    ax.errorbar(
        CAPS,
        means,
        yerr=[np.array(means) - lows, np.array(highs) - means],
        fmt="D",
        markersize=6,
        color=".12",
        capsize=5,
        zorder=4,
    )
    ax.set_xscale("log", base=2)
    ax.set_xlim(76000, 12700)
    ax.set_xticks(CAPS, ["62,500", "15,625"])
    ax.set_ylim(bottom=0)
    ax.set_title(r"$L\geq$ " + label)
    ax.set_xlabel("Timestep (s)")
    ax.set_ylabel(f"Final debris count ({unit})")
    ax.grid(axis="y", alpha=0.2)
fig.suptitle("Final debris populations after 150 years", fontsize=13)
fig.legend(
    handles=[
        Line2D(
            [],
            [],
            marker="o",
            color="none",
            markerfacecolor="#277ca4",
            markersize=5,
            label="Individual realizations",
        ),
        Line2D(
            [],
            [],
            marker="D",
            color=".12",
            linestyle="none",
            markersize=5,
            label="Arithmetic mean; whiskers: 95% bootstrap interval",
        ),
    ],
    loc="outside lower center",
    ncol=2,
    frameon=False,
    fontsize=9,
)
fig.savefig(SOURCE / "timestep_population_endpoints.png", dpi=300, bbox_inches="tight")
plt.close(fig)
summary = pd.DataFrame(rows)
summary.to_csv(DATA / "full_run_statistics.csv", index=False)

conditional = pd.read_csv(INPUT / "conditional_raw.csv")
conditional = conditional[conditional["mode"] == "individual"].copy()
assert len(conditional) == 1024 and conditional.leaped_collisions.eq(0).all()
assert conditional.duration_s.eq(6250000).all()
assert conditional.groupby(["checkpoint_year", "cap_s"]).size().eq(128).all()
conditional.to_csv(DATA / "short_continuation_endpoints.csv", index=False)
short_rows = []
fig, axes = plt.subplots(2, 2, figsize=(8, 6), layout="constrained")
for row, year in enumerate([100, 150]):
    for col, (length, label, scale, unit) in enumerate(
        [(0.001, "1 mm", 1e6, "millions"), (0.1, "10 cm", 1, "count")]
    ):
        ax = axes[row, col]
        caps = sorted(conditional.cap_s.unique(), reverse=True)
        means, lows, highs = [], [], []
        for cap in caps:
            group = conditional[
                (conditional.checkpoint_year == year) & (conditional.cap_s == cap)
            ]
            values = group[f"delta_debris_ge_{length:g}_m"].to_numpy(float)
            mean, lo, hi = mean_interval(values)
            short_rows.append(
                dict(
                    starting_year=year,
                    maximum_timestep_s=cap,
                    minimum_length_m=length,
                    duration_s=6250000,
                    n=len(values),
                    mean_net_change=mean,
                    ci95_low=lo,
                    ci95_high=hi,
                )
            )
            means.append(mean / scale)
            lows.append(lo / scale)
            highs.append(hi / scale)
        ax.errorbar(
            caps,
            means,
            yerr=[np.array(means) - lows, np.array(highs) - means],
            fmt="o-",
            markersize=4,
            color="#277ca4",
            capsize=4,
        )
        ax.set_xscale("log", base=2)
        ax.set_xlim(76000, 6500)
        ax.set_xticks(caps, ["62,500", "31,250", "15,625", "7,812.5"], fontsize=9)
        ax.set_title(f"Year-{year} starting population\n" + r"$L\geq$ " + label)
        ax.set_ylabel(
            "Mean net debris change" + (" (millions)" if scale == 1e6 else "")
        )
        if row == 1:
            ax.set_xlabel("Maximum timestep (s)")
        ax.grid(alpha=0.2)
fig.suptitle(
    "Short-window timestep refinement (0.198 years; 128 realizations per setting)",
    fontsize=11,
)
fig.savefig(
    SOURCE / "timestep_short_window_refinement.png", dpi=300, bbox_inches="tight"
)
plt.close(fig)
pd.DataFrame(short_rows).to_csv(DATA / "short_continuation_statistics.csv", index=False)

caption = r"""% Requires \usepackage{graphicx,float}; source/ is beside main.tex.
\subsection{Sensitivity to the maximum timestep}
\begin{figure}[H]
    \centering
    \includegraphics[width=\linewidth]{source/timestep_population_endpoints.png}
    \caption{Final debris populations after 50 years of linearly increasing
    payload launches followed by 100 years without launches, with 90\% PMD
    compliance. The maximum adaptive timestep is 62,500 or 15,625~s.
    Each setting uses eight realizations with the same seed identifiers
    (20000--20007). Blue dots show individual endpoints; black diamonds
    show arithmetic means, with 95\% percentile-bootstrap confidence
    intervals from 20,000 resamples. Horizontal offsets of individual
    points are for visibility. Dotted lines join the means as a visual
    guide. All panels use linear population axes. Collision events are
    sampled individually and individual breakup clouds are used throughout.
    These two timestep settings assess sensitivity but do not establish
    a converged limiting population.}
    \label{fig:timestep-population-sensitivity}
\end{figure}
"""
(HERE / "timestep_sensitivity.tex").write_text(caption)
(
    HERE / "short_window_refinement.tex"
).write_text(r"""% Optional supplementary figure; requires \usepackage{graphicx,float}.
\begin{figure}[H]
    \centering
    \includegraphics[width=\linewidth]{source/timestep_short_window_refinement.png}
    \caption{Short-window timestep refinement from common saved year-100
    (top) and year-150 (bottom) populations. Each timestep setting uses
    128 realizations over 6,250,000~s (approximately 0.198 years), with
    individual collision sampling and individual breakup clouds. Points
    show mean net debris-count changes over that interval, with 95\%
    percentile-bootstrap confidence intervals from 20,000 resamples.
    Lines join the means as a visual guide. These conditional checks
    examine local timestep sensitivity and do not demonstrate convergence
    of the complete 150-year trajectories.}
    \label{fig:timestep-short-window-refinement}
\end{figure}
""")
table_lines = [
    r"% Requires \usepackage{booktabs}.",
    r"\begin{table}[htbp]",
    r"\centering",
    r"\small",
    r"\begin{tabular}{rccc}",
    r"\toprule",
    r"Maximum step (s) & $L\geq1$ mm & $L\geq1$ cm & $L\geq10$ cm \\",
    r" & (billions) & (millions) & (thousands) \\",
    r"\midrule",
]
for cap in CAPS:
    entries = []
    for length, _, scale, _ in THRESHOLDS:
        s = summary[
            (summary.maximum_timestep_s == cap) & (summary.minimum_length_m == length)
        ].iloc[0]
        entries.append(
            f"{s.mean_count / scale:.2f} [{s.ci95_low / scale:.2f}, {s.ci95_high / scale:.2f}]"
        )
    table_lines.append(f"{cap:,.0f} & " + " & ".join(entries) + r" \\")
table_lines += [
    r"\bottomrule",
    r"\end{tabular}",
    r"\caption{Mean final debris counts after 50 launch years and 100 no-launch years with 90\% PMD. Each timestep cap uses eight realizations with seed identifiers 20000--20007, individual collision sampling, and individual breakup clouds. Brackets contain 95\% percentile-bootstrap intervals for the arithmetic mean.}",
    r"\label{tab:timestep-population-sensitivity}",
    r"\end{table}",
]
(HERE / "timestep_sensitivity_table.tex").write_text("\n".join(table_lines) + "\n")
md = [
    "# Timestep sensitivity of debris populations",
    "",
    "The main figure uses complete 150-year trajectories: 50 years of linear launches, then 100 years without launches, with 90% PMD. Only individual collision sampling and individual breakup clouds are included. The same eight seed identifiers are used at both caps; shared seeds do not imply identical physical event histories. The extra eight coarse-cap realizations are omitted to keep the comparison balanced.",
    "",
    "| Maximum timestep (s) | ≥1 mm (billions) | ≥1 cm (millions) | ≥10 cm (thousands) |",
    "|---|---|---|---|",
]
for cap in CAPS:
    entries = []
    for length, _, scale, _ in THRESHOLDS:
        s = summary[
            (summary.maximum_timestep_s == cap) & (summary.minimum_length_m == length)
        ].iloc[0]
        entries.append(
            f"{s.mean_count / scale:.2f} [{s.ci95_low / scale:.2f}, {s.ci95_high / scale:.2f}]"
        )
    md.append(f"| {cap:,.0f} | " + " | ".join(entries) + " |")
md += [
    "",
    "Entries are arithmetic means [95% percentile-bootstrap confidence intervals]; n=8 per cap, 20,000 resamples. Intervals quantify mean-estimation uncertainty, not the range of individual outcomes or uncertainty in physical inputs.",
    "",
    "## Interpretation",
    "",
    "The mean ≥1 mm final population increases from 7.05 to 20.72 billion when the cap decreases from 62,500 to 15,625 seconds. This demonstrates substantial timestep sensitivity in these ensembles, not convergence. The ≥1 cm and ≥10 cm mean populations change much less, but their uncertainty also prevents a claim of convergence. Only two caps were tested over the full horizon, so neither an asymptote nor a convergence order can be estimated reliably.",
    "",
    "The optional short-window figure uses four caps and 128 continuations per setting. Net debris changes are shown instead of final counts so that the large shared starting inventory cannot hide timestep effects. These are approximately 0.198-year continuations from fixed populations and must not be combined with the 150-year endpoints or presented as full-horizon convergence.",
    "",
    "## Files",
    "",
    "- `timestep_sensitivity.tex`: main PNG figure and caption; copy `source/` beside main.tex.",
    "- `timestep_sensitivity_table.tex`: alternative table; requires booktabs.",
    "- `short_window_refinement.tex`: optional four-cap diagnostic figure.",
    "- `data/`: raw endpoint extracts and plotted summaries.",
    "- `make_figures.py`: reproducible saved-output plotting; no new simulations.",
    "",
    "These plots use one consistent numerical implementation. Older timestep plots from a different backend are not pooled with these results.",
]
(HERE / "README.md").write_text("\n".join(md) + "\n")
manifest = {
    str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in HERE.rglob("*")
    if p.is_file() and p.name != "manifest.json"
}
(HERE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
with zipfile.ZipFile(HERE.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED) as z:
    for name in [*manifest, "manifest.json"]:
        z.write(HERE / name, name)
print(summary.to_string(index=False))
print("Wrote", HERE.with_suffix(".zip"))
