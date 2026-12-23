"""Recalculate the short-paper assets from frozen saved-output extracts.

No simulation imports or simulation runs. Default operation is self-contained.
Use --extract --repo /path/to/repository only to refresh the frozen inputs from
the original study. Requires numpy, pandas and matplotlib.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PACK = Path(__file__).resolve().parent
DATA = PACK / "data"
THRESHOLDS = {"0.001": "1 mm", "0.01": "1 cm", "0.1": "10 cm"}
LENGTH_BINS = ["0.001_to_0.01", "0.01_to_0.1", "0.1_to_1", "1_to_10", "10_to_100"]
YEAR_S = 31557600.0


def save(frame: pd.DataFrame, name: str) -> None:
    frame.to_csv(DATA / name, index=False, float_format="%.17g")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract(repo: Path) -> None:
    tables = repo / "reports/final_analysis_20261221/tables"
    sources: dict[str, str] = {}

    def record(path: Path) -> None:
        sources[str(path.relative_to(repo))] = digest(path)

    def table(name: str) -> pd.DataFrame:
        path = tables / name
        record(path)
        return pd.read_csv(path)

    baseline = table("baseline_per_run.csv")
    snapshots = []
    for run in baseline.to_dict("records"):
        folder = repo / run["source_directory"]
        path = folder / "environment.csv"
        record(path)
        metadata_path = folder / "metadata.json"
        record(metadata_path)
        metadata = json.loads(metadata_path.read_text())
        assert metadata["status"] == "complete"
        assert metadata["core_config"]["dt_max"] == 62500.0
        env = pd.read_csv(path)
        cats = [
            "catastrophic_" + pair + "_events"
            for pair in [
                "active_active",
                "active_derelict",
                "active_debris",
                "derelict_derelict",
                "derelict_debris",
            ]
        ]
        np.testing.assert_array_equal(
            env[cats].sum(axis=1), env.catastrophic_intact_events
        )
        assert int(env.skipped_events.sum()) == 0
        cumulative = pd.DataFrame(
            {"catastrophic_intact_cumulative": env.catastrophic_intact_events.cumsum()}
        )
        for i, threshold in enumerate(THRESHOLDS):
            for process in ["fragmentation", "atmosphere", "sourcesink"]:
                columns = [
                    f"{process}_delta_debris_{b}_m_count" for b in LENGTH_BINS[i:]
                ]
                cumulative[f"{process}_ge_{threshold}_m_cumulative"] = (
                    env[columns].sum(axis=1).cumsum()
                )
        g = int(run["growth_years"])
        for role, year in [
            ("launch_cutoff", g),
            ("late_window_start", g + 50),
            ("final", g + 100),
        ]:
            indices = np.flatnonzero(
                np.isclose(env.time_s, year * YEAR_S, rtol=0, atol=1e-6)
            )
            assert len(indices) == 1, (folder, year)
            index = int(indices[0])
            values = env.iloc[index]
            row = {key: run[key] for key in ["growth_years", "pmd", "seed"]}
            row.update(role=role, year=year, source_directory=run["source_directory"])
            for column in ["active_count", "derelict_count"] + [
                f"debris_ge_{t}_m" for t in THRESHOLDS
            ]:
                row[column] = int(values[column])
            row.update({k: int(v) for k, v in cumulative.iloc[index].items()})
            snapshots.append(row)
    frozen = pd.DataFrame(snapshots).sort_values(
        ["growth_years", "pmd", "seed", "year"]
    )
    save(frozen, "baseline_snapshots.csv")

    numerical = []
    for run in baseline.query(
        "growth_years == 50 and pmd == 0.9 and seed <= 44"
    ).to_dict("records"):
        numerical.append(
            {
                "variant": "baseline",
                "cap_s": 62500,
                "seed": run["seed"],
                "growth_years": 50,
                "pmd": 0.9,
                "end_year": 150,
                **{
                    f"debris_ge_{t}_m": int(run[f"debris_ge_{t}_m"]) for t in THRESHOLDS
                },
                "source_directory": run["source_directory"],
            }
        )
    new = table("new_runs.csv")
    for run in new[new.variant.isin(["half_timestep", "quarter_timestep"])].to_dict(
        "records"
    ):
        folder = repo / run["source_directory"]
        for name in ["metadata.json", "summary.json", "environment.csv"]:
            record(folder / name)
        metadata = json.loads((folder / "metadata.json").read_text())
        assert metadata["status"] == "complete"
        assert metadata["collision_config"]["module_name"] == "tools.collision.full"
        assert (
            metadata["fragmentation_config"]["module_name"]
            == "tools.fragmentation.full"
        )
        cap = int(metadata["core_config"]["dt_max"])
        assert (
            cap == {"half_timestep": 31250, "quarter_timestep": 15625}[run["variant"]]
        )
        final = pd.read_csv(folder / "environment.csv").iloc[-1]
        assert final.year == 150
        for t in THRESHOLDS:
            assert int(final[f"debris_ge_{t}_m"]) == int(run[f"debris_ge_{t}_m"])
        numerical.append(
            {
                "variant": run["variant"],
                "cap_s": cap,
                "seed": run["seed"],
                "growth_years": 50,
                "pmd": 0.9,
                "end_year": 150,
                **{
                    f"debris_ge_{t}_m": int(run[f"debris_ge_{t}_m"]) for t in THRESHOLDS
                },
                "source_directory": run["source_directory"],
            }
        )
    save(
        pd.DataFrame(numerical).sort_values(["cap_s", "seed"], ascending=[False, True]),
        "numerical_endpoints.csv",
    )
    native = table("pyssem_reference_comparisons.csv")
    save(native, "native_reference.csv")
    for path in native.source_csv.unique():
        record(repo / path)
    tolerance = table("native_reference_tolerance_check.csv")
    save(tolerance, "reference_tolerance.csv")
    for path in tolerance.source:
        record(repo / path)
    for path in [
        "results/final_analysis_20261221/archive_audit.json",
        "results/final_analysis_20261221/final_validation.json",
    ]:
        record(repo / path)
    (PACK / "provenance.json").write_text(
        json.dumps(
            {
                "description": "Frozen saved-output extracts; no new simulations. Paths relative to original repository.",
                "archive_note": "60 archived optimized-backend trajectories; six current-full seed-42 reproductions match exactly. See archive_audit.json in the wider study.",
                "new_run_note": "Refined timestep runs used unchanged full modules with study-only np import shim; this pack does not import those modules.",
                "source_sha256": sources,
            },
            indent=2,
        )
        + "\n"
    )
    parameters = {
        "mode": "full (optimized production); historical optimized baselines audited and reproduced",
        "scenario": "linear payload launches followed by zero launches",
        "launch_duration_years": [30, 50],
        "no_launch_duration_years": 100,
        "pmd_compliance": [0.9, 0.95, 0.99],
        "baseline_seeds": list(range(42, 52)),
        "baseline_cap_s": 62500,
        "refined_caps_s": [31250, 15625],
        "refinement_seeds": [42, 43, 44],
        "refinement_condition": {"growth_years": 50, "pmd": 0.9},
        "late_window_years": 50,
        "seconds_per_year": YEAR_S,
        "launch_rate_payloads_per_year": "4400 + 998.5 * elapsed_years",
        "launch_intercept_per_year": 4400,
        "launch_slope_per_year_squared": 998.5,
        "nominal_operational_lifetime_years": 15,
        "pmd_definition": "Successful retirement removes a satellite immediately; failures become derelicts. Not retrospective removal of existing debris.",
        "baseline_shell_width_km": 50,
        "shell_domain_km": [200, 2000],
        "thresholds_m": [0.001, 0.01, 0.1],
        "tracked_upper_length_edge_m": 100,
        "percentiles": "10th and 90th sample percentiles with linear interpolation; realization spread, not confidence intervals",
        "growing_definition": "strictly final count > launch-cutoff count, evaluated before rounding",
    }
    (DATA / "experiment_parameters.json").write_text(
        json.dumps(parameters, indent=2) + "\n"
    )


def calculate() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    snapshots = pd.read_csv(DATA / "baseline_snapshots.csv")
    assert len(snapshots) == 180
    assert not snapshots.duplicated(["growth_years", "pmd", "seed", "role"]).any()
    rows = []
    for (g, pmd, seed), group in snapshots.groupby(["growth_years", "pmd", "seed"]):
        by_role = group.set_index("role")
        cut, late, final = [
            by_role.loc[role]
            for role in ["launch_cutoff", "late_window_start", "final"]
        ]
        assert (cut.year, late.year, final.year) == (g, g + 50, g + 100)
        row = {
            "growth_years": g,
            "pmd": pmd,
            "seed": seed,
            "cutoff_year": g,
            "late_start_year": g + 50,
            "final_year": g + 100,
            "final_derelict_count": int(final.derelict_count),
            "final_active_count": int(final.active_count),
        }
        cats = int(
            final.catastrophic_intact_cumulative - late.catastrophic_intact_cumulative
        )
        row["late_catastrophic_intact_events"] = cats
        row["late_catastrophic_intact_rate_per_year"] = cats / 50
        for t in THRESHOLDS:
            prefix = f"debris_ge_{t}_m"
            ncut, nlate, nfinal = [int(value[prefix]) for value in [cut, late, final]]
            row.update(
                {
                    prefix + "_cutoff": ncut,
                    prefix + "_late_start": nlate,
                    prefix + "_final": nfinal,
                    prefix + "_growth_factor": nfinal / ncut,
                    prefix + "_growing_century": nfinal > ncut,
                    prefix + "_growing_late": nfinal > nlate,
                    prefix + "_late_net_per_year": (nfinal - nlate) / 50,
                }
            )
            budget = 0
            for process in ["fragmentation", "atmosphere", "sourcesink"]:
                key = f"{process}_ge_{t}_m_cumulative"
                delta = int(final[key] - late[key])
                row[prefix + f"_late_{process}_net"] = delta
                budget += delta
            row[prefix + "_late_budget_residual"] = nfinal - nlate - budget
            assert row[prefix + "_late_budget_residual"] == 0
            assert row[prefix + "_late_sourcesink_net"] == 0
        row["final_inactive_count"] = (
            row["debris_ge_0.001_m_final"] + row["final_derelict_count"]
        )
        rows.append(row)
    per_run = pd.DataFrame(rows)
    assert len(per_run) == 60
    assert (per_run.groupby(["growth_years", "pmd"]).size() == 10).all()
    save(per_run, "baseline_per_run.csv")
    statistics = []
    for (g, pmd), group in per_run.groupby(["growth_years", "pmd"]):
        assert set(group.seed) == set(range(42, 52))
        for t in THRESHOLDS:
            prefix = f"debris_ge_{t}_m"
            factors = group[prefix + "_growth_factor"]
            endpoints = group[prefix + "_final"]
            statistics.append(
                {
                    "growth_years": g,
                    "pmd": pmd,
                    "threshold_m": float(t),
                    "n": len(group),
                    "factor_median": factors.median(),
                    "factor_p10": factors.quantile(0.1),
                    "factor_p90": factors.quantile(0.9),
                    "final_mean": endpoints.mean(),
                    "final_median": endpoints.median(),
                    "final_p10": endpoints.quantile(0.1),
                    "final_p90": endpoints.quantile(0.9),
                    "growing_century": int(group[prefix + "_growing_century"].sum()),
                    "growing_late": int(group[prefix + "_growing_late"].sum()),
                    "late_net_mean_per_year": group[
                        prefix + "_late_net_per_year"
                    ].mean(),
                    "late_fragmentation_net_mean_per_year": group[
                        prefix + "_late_fragmentation_net"
                    ].mean()
                    / 50,
                    "late_atmosphere_net_mean_per_year": group[
                        prefix + "_late_atmosphere_net"
                    ].mean()
                    / 50,
                    "late_catastrophic_intact_median_per_year": group.late_catastrophic_intact_rate_per_year.median(),
                }
            )
    stats = pd.DataFrame(statistics)
    save(stats, "baseline_condition_statistics.csv")
    save(stats[stats.threshold_m.isin([0.001, 0.1])], "growth_factor_statistics.csv")
    main = stats[stats.threshold_m == 0.1].copy()
    main.to_csv(
        PACK / "tables/main_results_table.csv", index=False, float_format="%.17g"
    )

    native = pd.read_csv(DATA / "native_reference.csv")
    native_rows = []
    for old in native.to_dict("records"):
        group = per_run[
            (per_run.growth_years == old["growth_years"]) & (per_run.pmd == old["pmd"])
        ]
        mean = group.final_inactive_count.mean()
        np.testing.assert_allclose(mean, old["inactive_stochastic_mean"], rtol=1e-14)
        ratio = mean / old["inactive_pyssem"]
        np.testing.assert_allclose(
            ratio, old["stochastic_mean_over_pyssem"], rtol=1e-14
        )
        native_rows.append(
            {
                "growth_years": old["growth_years"],
                "pmd": old["pmd"],
                "n": len(group),
                "inactive_stochastic_mean": mean,
                "inactive_pyssem": old["inactive_pyssem"],
                "mean_over_native": ratio,
                "fresh_reference_reproduced": old["fresh_reference_reproduced"],
            }
        )
    save(pd.DataFrame(native_rows), "native_comparison_calculated.csv")
    tol = pd.read_csv(DATA / "reference_tolerance.csv").set_index("label")
    nominal, tight = (
        tol.loc["nominal", "inactive_count"],
        tol.loc["tighter", "inactive_count"],
    )
    tolerance_delta = abs(tight - nominal) / nominal

    numerical = pd.read_csv(DATA / "numerical_endpoints.csv")
    assert len(numerical) == 9
    assert not numerical.duplicated(["cap_s", "seed"]).any()
    assert (numerical.growth_years == 50).all()
    assert (numerical.pmd == 0.9).all()
    assert (numerical.end_year == 150).all()
    for endpoint in numerical[numerical.cap_s == 62500].to_dict("records"):
        baseline = per_run[
            (per_run.growth_years == 50)
            & (per_run.pmd == 0.9)
            & (per_run.seed == endpoint["seed"])
        ].iloc[0]
        for t in THRESHOLDS:
            assert endpoint[f"debris_ge_{t}_m"] == baseline[f"debris_ge_{t}_m_final"]
    numerical_stats = []
    for cap, group in numerical.groupby("cap_s", sort=False):
        assert set(group.seed) == {42, 43, 44}
        for t in ["0.001", "0.1"]:
            values = group[f"debris_ge_{t}_m"]
            numerical_stats.append(
                {
                    "cap_s": cap,
                    "threshold_m": float(t),
                    "n": 3,
                    "final_mean": values.mean(),
                    "final_median": values.median(),
                    "final_min": values.min(),
                    "final_max": values.max(),
                }
            )
    numerical_stats = pd.DataFrame(numerical_stats)
    save(numerical_stats, "numerical_summary.csv")
    launches = pd.DataFrame(
        [
            {
                "launch_years": t,
                "cutoff_rate_payloads_per_year": 4400 + 998.5 * t,
                "expected_payloads_launched": 4400 * t + 0.5 * 998.5 * t**2,
            }
            for t in [30, 50]
        ]
    )
    save(launches, "expected_launches.csv")
    checks = {
        "baseline_runs": 60,
        "snapshots": 180,
        "timestep_runs": 9,
        "all_late_population_budgets_close_exactly": True,
        "baseline_skipped_events": 0,
        "native_tested_tolerance_relative_change": tolerance_delta,
        "note": "Checks establish extraction/arithmetic consistency, not physical accuracy or numerical convergence.",
    }
    (PACK / "validation.json").write_text(json.dumps(checks, indent=2) + "\n")
    return per_run, stats, numerical_stats


def make_table(stats: pd.DataFrame) -> None:
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        r"\small",
        r"\caption{Late evolution after launches stop. Each row contains ten full-backend realizations. Net change is for debris with $L\geq10$ cm; catastrophic events involve at least one intact satellite or derelict. Both rates use the final 50 years (years 80--130 or 100--150). Net rates are ensemble means; event rates are ensemble medians.}",
        r"\label{tab:paper-late-evolution}",
        r"\begin{tabular}{rrrr}",
        r"\toprule",
        r"Launch years & PMD & Net change & Catastrophic events \\",
        r" & (\%) & (objects yr$^{-1}$) & (events yr$^{-1}$) \\",
        r"\midrule",
    ]
    for row in stats[stats.threshold_m == 0.1].to_dict("records"):
        lines.append(
            f"{row['growth_years']:.0f} & {100 * row['pmd']:.0f} & {row['late_net_mean_per_year']:+,.1f} & {row['late_catastrophic_intact_median_per_year']:.2f} "
            + r"\\"
        )
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    (PACK / "tables/main_results_table.tex").write_text("\n".join(lines) + "\n")


def make_plot(per_run: pd.DataFrame) -> None:
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.size": 10,
            "axes.labelsize": 10,
            "axes.titlesize": 11,
            "legend.fontsize": 9,
            "pdf.fonttype": 42,
        }
    )
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.9), layout="constrained")
    colors = {30: "#176a9b", 50: "#bd501b"}
    for ax, t, title in zip(
        axes,
        ["0.001", "0.1"],
        ["(a) Debris $L \\geq 1$ mm", "(b) Debris $L \\geq 10$ cm"],
    ):
        for g, offset, marker in [(30, -0.12, "o"), (50, 0.12, "s")]:
            for x, pmd in enumerate([0.9, 0.95, 0.99]):
                values = (
                    per_run[(per_run.growth_years == g) & (per_run.pmd == pmd)]
                    .sort_values("seed")[f"debris_ge_{t}_m_growth_factor"]
                    .to_numpy()
                )
                lo, med, hi = np.quantile(values, [0.1, 0.5, 0.9])
                center = x + offset
                ax.scatter(
                    center + np.linspace(-0.065, 0.065, len(values)),
                    values,
                    s=13,
                    alpha=0.45,
                    color=colors[g],
                    edgecolors="none",
                    zorder=2,
                )
                ax.vlines(center, lo, hi, color=colors[g], linewidth=1.7, zorder=3)
                ax.hlines(
                    [lo, hi],
                    center - 0.035,
                    center + 0.035,
                    color=colors[g],
                    linewidth=1.3,
                )
                ax.plot(
                    center,
                    med,
                    marker,
                    color=colors[g],
                    markersize=5,
                    label=f"{g} launch years" if x == 0 else None,
                    zorder=4,
                )
        ax.axhline(1, color="0.35", linestyle="--", linewidth=0.9, zorder=1)
        ax.set_yscale("log")
        ax.set_xticks([0, 1, 2], ["90", "95", "99"])
        ax.set_xlim(-0.48, 2.48)
        ax.set_xlabel("PMD compliance (%)")
        ax.set_title(title)
        ax.grid(axis="y", which="major", color=".9", linewidth=0.6)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Post-launch growth factor")
    axes[0].legend(loc="upper right", frameon=False)
    for suffix in ["pdf", "png", "svg"]:
        fig.savefig(PACK / f"figures/post_launch_growth.{suffix}", dpi=240)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--repo", type=Path, default=PACK.parents[1])
    args = parser.parse_args()
    if args.extract:
        extract(args.repo.resolve())
    per_run, stats, _ = calculate()
    make_table(stats)
    make_plot(per_run)
    print(
        "Verified 60 baseline runs, 9 timestep runs, six native comparisons and exact late count budgets."
    )
    print(
        "Regenerated paper table and growth figure from frozen data; no simulations run."
    )


if __name__ == "__main__":
    main()
