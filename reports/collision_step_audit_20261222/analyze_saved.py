"""Audit collision counts from the exact 60 trajectories used in paper figures."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
YEAR = 365.25 * 86400
snapshots = pd.read_csv(
    ROOT / "reports/paper_results_pack_20261222/data/baseline_snapshots.csv"
)
cases = snapshots[["growth_years", "pmd", "seed", "source_directory"]].drop_duplicates()
assert len(cases) == 60
intervals, runrows = [], []
for case in cases.to_dict("records"):
    path = ROOT / case["source_directory"]
    metadata = json.loads((path / "metadata.json").read_text())
    cfg = metadata["core_config"]
    cap = cfg["dt_max"]
    table = pd.read_csv(
        path / "simulation.csv",
        usecols=["time_s", "dt_s", "shell_index", "collision_events"],
    )
    table = table[table.dt_s.gt(0)].copy()
    assert table.collision_events.ge(0).all()
    table["events_per_cap_seconds"] = table.collision_events * cap / table.dt_s
    group = table.groupby("time_s", sort=True)
    maxima = table.loc[group.events_per_cap_seconds.idxmax()].set_index("time_s")
    total = group.collision_events.sum()
    info = pd.DataFrame(
        {
            "growth_years": case["growth_years"],
            "pmd": case["pmd"],
            "seed": case["seed"],
            "end_time_s": maxima.index,
            "interval_seconds": maxima.dt_s,
            "busiest_shell_index": maxima.shell_index,
            "busiest_shell_events_per_62500s": maxima.events_per_cap_seconds,
            "all_shell_events_per_62500s": total * cap / maxima.dt_s,
            "total_interval_events": total,
        }
    ).reset_index(drop=True)
    info["end_year"] = info.end_time_s / YEAR
    info["busiest_shell_lower_km"] = 200 + 50 * info.busiest_shell_index
    info["busiest_shell_upper_km"] = info.busiest_shell_lower_km + 50
    intervals.append(info)
    peak = info.loc[info.busiest_shell_events_per_62500s.idxmax()]
    final = info.iloc[-1]
    summary = json.loads((path / "summary.json").read_text())
    if isinstance(summary, list):
        summary = summary[0]
    late = info[
        info.end_year.gt(case["growth_years"] + 50 + 1e-8)
    ].total_interval_events.sum()
    saved_late = summary.get("late_collision_events")
    agrees = saved_late is None or int(late) == int(saved_late)
    runrows.append(
        dict(
            **case,
            collision_target_n=cfg["n"],
            timestep_cap_s=cap,
            peak_interval_averaged_events_per_shell_per_62500s=peak.busiest_shell_events_per_62500s,
            peak_end_year=peak.end_year,
            peak_shell_lower_km=peak.busiest_shell_lower_km,
            final_interval_busiest_shell_events_per_62500s=final.busiest_shell_events_per_62500s,
            final_interval_all_shell_events_per_62500s=final.all_shell_events_per_62500s,
            saved_late_collision_events=saved_late,
            recomputed_late_collision_events=int(late),
            late_budget_matches=agrees,
        )
    )
    print(
        "READ",
        case["growth_years"],
        case["pmd"],
        case["seed"],
        "peak",
        round(peak.busiest_shell_events_per_62500s, 3),
        "budget",
        agrees,
        flush=True,
    )
all_intervals = pd.concat(intervals, ignore_index=True)
runs = pd.DataFrame(runrows)
assert runs.late_budget_matches.all(), (
    "Saved collision totals disagree; investigate before interpretation."
)
assert runs.collision_target_n.eq(10**12).all() and runs.timestep_cap_s.eq(62500).all()
all_intervals.to_csv(HERE / "recorded_interval_collision_rates.csv", index=False)
runs.to_csv(HERE / "per_run_collision_summary.csv", index=False)


def weighted_quantile(values, weights, q):
    i = np.argsort(values)
    return float(
        np.interp(
            q * np.sum(weights), np.cumsum(weights[i]) - 0.5 * weights[i], values[i]
        )
    )


rows = []
for (growth, pmd), group in runs.groupby(["growth_years", "pmd"]):
    timegroup = all_intervals[
        (all_intervals.growth_years == growth)
        & (all_intervals.pmd == pmd)
        & all_intervals.end_year.gt(growth)
    ]
    values = timegroup.busiest_shell_events_per_62500s.to_numpy()
    weights = timegroup.interval_seconds.to_numpy()
    peak = group.loc[group.peak_interval_averaged_events_per_shell_per_62500s.idxmax()]
    rows.append(
        dict(
            growth_years=growth,
            pmd=pmd,
            n_runs=len(group),
            no_launch_time_weighted_median_busiest_shell_events_per_62500s=weighted_quantile(
                values, weights, 0.5
            ),
            no_launch_time_weighted_p95_busiest_shell_events_per_62500s=weighted_quantile(
                values, weights, 0.95
            ),
            median_final_busiest_shell_events_per_62500s=group.final_interval_busiest_shell_events_per_62500s.median(),
            min_final_busiest_shell_events_per_62500s=group.final_interval_busiest_shell_events_per_62500s.min(),
            max_final_busiest_shell_events_per_62500s=group.final_interval_busiest_shell_events_per_62500s.max(),
            maximum_recorded_interval_average=peak.peak_interval_averaged_events_per_shell_per_62500s,
            peak_seed=peak.seed,
            peak_end_year=peak.peak_end_year,
            peak_shell_lower_km=peak.peak_shell_lower_km,
            median_final_all_shell_events_per_62500s=group.final_interval_all_shell_events_per_62500s.median(),
        )
    )
conditions = pd.DataFrame(rows)
conditions.to_csv(HERE / "condition_collision_summary.csv", index=False)
print("CONDITION SUMMARY", conditions.to_string(index=False), sep="\n")
(HERE / "validation.json").write_text(
    json.dumps(
        dict(
            main_trajectories=60,
            all_late_collision_budgets_match=True,
            collision_target_n=10**12,
            timestep_cap_s=62500,
            exact_step_extrema_available=False,
        ),
        indent=2,
    )
    + "\n"
)
