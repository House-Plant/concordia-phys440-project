"""Independent saved-output analysis of the individual/tau experiments."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, t

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = ROOT / "results/convergence_equivalence_20261222"
DATA = HERE / "data"
FIG = HERE / "figures"
THRESHOLDS = [0.001, 0.01, 0.1]


def read(path):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def pair_stats(reference, candidate, key, rng):
    a = reference.set_index("seed")[key].sort_index()
    b = candidate.set_index("seed")[key].sort_index()
    assert a.index.equals(b.index)
    x, y = a.to_numpy(float), b.to_numpy(float)
    n = len(x)
    assert n >= 2 and np.isfinite(x).all() and np.isfinite(y).all()
    indices = rng.integers(n, size=(20000, n))
    bx, by = x[indices].mean(axis=1), y[indices].mean(axis=1)
    ratio = y.mean() / x.mean() - 1
    interval = np.quantile(by / bx - 1, [0.025, 0.05, 0.95, 0.975])
    variance_x = float(x.var(ddof=1))
    variance_y = float(y.var(ddof=1))
    correlation = (
        float(np.corrcoef(x, y)[0, 1]) if variance_x > 0 and variance_y > 0 else None
    )
    result = dict(
        n=n,
        reference_mean=float(x.mean()),
        candidate_mean=float(y.mean()),
        reference_sd=float(x.std(ddof=1)),
        candidate_sd=float(y.std(ddof=1)),
        reference_mean_mcse=float(x.std(ddof=1) / np.sqrt(n)),
        candidate_mean_mcse=float(y.std(ddof=1) / np.sqrt(n)),
        relative_mean_difference=float(ratio),
        paired_correlation=correlation,
        ratio_ci95_low=float(interval[0]),
        ratio_ci90_low=float(interval[1]),
        ratio_ci90_high=float(interval[2]),
        ratio_ci95_high=float(interval[3]),
        variance_ratio=variance_y / variance_x if variance_x else None,
        ks_statistic=float(ks_2samp(x, y).statistic),
    )
    for delta, name in [(0.05, "5pct"), (0.1, "10pct")]:
        lower, upper = y - (1 - delta) * x, y - (1 + delta) * x
        sem_lower, sem_upper = (
            lower.std(ddof=1) / np.sqrt(n),
            upper.std(ddof=1) / np.sqrt(n),
        )
        p_lower = (
            float(t.sf(lower.mean() / sem_lower, n - 1))
            if sem_lower
            else float(lower.mean() <= 0)
        )
        p_upper = (
            float(t.cdf(upper.mean() / sem_upper, n - 1))
            if sem_upper
            else float(upper.mean() >= 0)
        )
        result[f"tost_p_{name}"] = max(p_lower, p_upper)
        result[f"ci95_within_{name}"] = bool(
            interval[0] > -delta and interval[3] < delta
        )
    # Net increments can be much smaller than the common starting inventory.
    increment = "delta_" + key
    if increment in reference.columns:
        dx = reference.set_index("seed")[increment].sort_index().to_numpy(float)
        dy = candidate.set_index("seed")[increment].sort_index().to_numpy(float)
        scale = np.abs(dx).mean()
        bootstrap_scale = np.abs(dx[indices]).mean(axis=1)
        scaled = (dy[indices].mean(axis=1) - dx[indices].mean(axis=1)) / bootstrap_scale
        lo, hi = np.quantile(scaled, [0.025, 0.975])
        result.update(
            reference_mean_increment=float(dx.mean()),
            candidate_mean_increment=float(dy.mean()),
            reference_mean_absolute_increment=float(scale),
            scaled_increment_difference=float((dy.mean() - dx.mean()) / scale),
            increment_ci95_low=float(lo),
            increment_ci95_high=float(hi),
            increment_ci95_within_10pct=bool(lo > -0.1 and hi < 0.1),
        )
    return result


def conditional_outputs():
    all_rows, pending = [], []
    for case in read(RAW / "plan_conditional.json") or []:
        folder = RAW / "conditional" / case["id"]
        metadata = read(folder / "metadata.json")
        if not metadata or metadata.get("status") != "complete":
            pending.append(case["id"])
            continue
        rows = read(folder / "records.json")
        assert len(rows) == 128 and sorted(r["seed"] for r in rows) == case["seeds"]
        assert metadata["fragmentation_config"]["hybrid"] is False
        assert metadata["fragmentation_config"]["sampling"] == "compiled"
        assert metadata["fragmentation_config"]["parallel_shells"] == 0
        assert metadata["collision_config"]["reuse_surviving_targets"]
        assert metadata["collision_config"]["hybrid"] == (case["mode"] == "tau")
        assert metadata["core_config"]["dt_max"] == case["cap_s"]
        assert metadata["collision_config"]["leap_epsilon"] == case["epsilon"]
        for row in rows:
            assert row["bulk_breakups"] == 0
            assert 0 <= row["skipped_events"] <= row["scheduled_collisions"]
            assert row["maximum_actual_step_s"] == case["cap_s"]
            assert 0 <= row["leaped_collisions"] <= row["scheduled_collisions"]
            if case["mode"] == "individual":
                assert row["leaped_collisions"] == 0
            all_rows.append(dict(case_id=case["id"], **row))
    frame = pd.DataFrame(all_rows)
    if frame.empty:
        return frame, pending
    frame.to_csv(DATA / "conditional_raw.csv", index=False)
    rng = np.random.default_rng(20261222)
    contrasts = []
    for (year, cap, epsilon), candidate in frame[frame["mode"] == "tau"].groupby(
        ["checkpoint_year", "cap_s", "epsilon"]
    ):
        reference = frame[
            (frame["mode"] == "individual")
            & (frame.checkpoint_year == year)
            & (frame.cap_s == cap)
        ]
        if len(reference) != len(candidate):
            continue
        for threshold in THRESHOLDS:
            summary = pair_stats(
                reference, candidate, f"debris_ge_{threshold:g}_m", rng
            )
            summary.update(
                checkpoint_year=int(year),
                cap_s=cap,
                epsilon=epsilon,
                threshold_m=threshold,
                mean_leaped_fraction=float(
                    (
                        candidate.leaped_collisions / candidate.scheduled_collisions
                    ).mean()
                ),
                reference_advance_s_mean=float(reference.advance_s.mean()),
                candidate_advance_s_mean=float(candidate.advance_s.mean()),
            )
            contrasts.append(summary)
    pd.DataFrame(contrasts).to_csv(
        DATA / "conditional_tau_comparisons.csv", index=False
    )
    step = []
    for year, group in frame[frame["mode"] == "individual"].groupby("checkpoint_year"):
        finest = group[group.cap_s == 7812.5]
        if finest.empty:
            continue
        for cap, candidate in group.groupby("cap_s"):
            for threshold in THRESHOLDS:
                summary = pair_stats(
                    finest, candidate, f"debris_ge_{threshold:g}_m", rng
                )
                summary.update(
                    checkpoint_year=int(year),
                    cap_s=cap,
                    reference_cap_s=7812.5,
                    threshold_m=threshold,
                )
                step.append(summary)
    pd.DataFrame(step).to_csv(DATA / "nonleaping_step_comparisons.csv", index=False)
    return frame, pending


def full_outputs():
    rows, pending = [], []
    for case in read(RAW / "plan_full.json") or []:
        folder = RAW / "full/cases" / case["id"]
        metadata = read(folder / "metadata.json")
        if not metadata or metadata.get("status") != "complete":
            pending.append(case["id"])
            continue
        summary = read(folder / "summary.json")
        diagnostics = read(folder / "numerical_diagnostics.json")
        if diagnostics is None:
            pending.append(case["id"])
            continue
        assert diagnostics["fragmentation_bulk_breakups"] == 0
        if case["model_mode"] == "individual":
            assert diagnostics["collision_leaped_events"] == 0
        assert (
            metadata["collision_config"]["module_name"] == "tools.collision.collision"
        )
        assert (
            metadata["fragmentation_config"]["module_name"]
            == "tools.fragmentation.fragmentation"
        )
        assert not metadata["fragmentation_config"]["hybrid"]
        env = pd.read_csv(folder / "environment.csv")
        assert env.time_s.iloc[-1] == 150 * 31557600.0
        assert all(
            (env.time_s == year * 31557600.0).sum() == 1 for year in [50, 100, 150]
        )
        categories = [
            c
            for c in env
            if c.endswith("_events")
            and c.startswith(("catastrophic_", "noncatastrophic_"))
            and c != "catastrophic_intact_events"
        ]
        scheduled = int(env.collision_events.sum())
        skipped = int(env.skipped_events.sum())
        assert scheduled - skipped == int(env[categories].to_numpy().sum())
        bins = ["0.001_to_0.01", "0.01_to_0.1", "0.1_to_1", "1_to_10", "10_to_100"]
        late = env[env.time_s > 100 * 31557600.0]
        start = env[env.time_s == 100 * 31557600.0].iloc[0]
        final = env.iloc[-1]
        for i, threshold in enumerate(THRESHOLDS):
            key = f"debris_ge_{threshold:g}_m"
            assert int(final[key]) == summary[key]
            change = sum(
                int(
                    late[[f"{process}_delta_debris_{b}_m_count" for b in bins[i:]]]
                    .to_numpy()
                    .sum()
                )
                for process in ["sourcesink", "fragmentation", "atmosphere"]
            )
            assert change == int(final[key]) - int(start[key])
        mass = [f"{p}_mass_kg" for p in ["active", "derelict", "debris"]]
        increments = sum(
            env[[f"{p}_delta_{c}" for c in mass]].to_numpy()
            for p in ["sourcesink", "fragmentation", "atmosphere"]
        )
        residual = (
            env[mass].to_numpy()
            - env[mass].iloc[0].to_numpy()
            - np.cumsum(increments, axis=0)
        )
        np.testing.assert_allclose(residual, 0, atol=1e-4)
        assert (
            (env[[f"debris_ge_{threshold:g}_m" for threshold in THRESHOLDS]] >= 0)
            .all()
            .all()
        )
        rows.append(
            dict(
                case_id=case["id"],
                mode=case["model_mode"],
                cap_s=case["settings"]["dt_max"],
                leaped_collisions=diagnostics["collision_leaped_events"],
                scheduled_collisions=scheduled,
                maximum_mass_ledger_residual_kg=float(np.abs(residual).max()),
                **summary,
            )
        )
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame, pending
    frame.to_csv(DATA / "full_raw.csv", index=False)
    rng = np.random.default_rng(20261223)
    comparisons = []
    for cap, group in frame.groupby("cap_s"):
        reference = group[group["mode"] == "individual"]
        candidate = group[group["mode"] == "tau"]
        common = set(reference.seed) & set(candidate.seed)
        reference = reference[reference.seed.isin(common)]
        candidate = candidate[candidate.seed.isin(common)]
        if len(common) < 2:
            continue
        for threshold in THRESHOLDS:
            result = pair_stats(reference, candidate, f"debris_ge_{threshold:g}_m", rng)
            result.update(cap_s=cap, threshold_m=threshold)
            comparisons.append(result)
    pd.DataFrame(comparisons).to_csv(DATA / "full_tau_comparisons.csv", index=False)
    step_comparisons = []
    individual = frame[frame["mode"] == "individual"]
    coarse = individual[individual.cap_s == 62500]
    fine = individual[individual.cap_s == 15625]
    common = set(coarse.seed) & set(fine.seed)
    if len(common) >= 2:
        coarse = coarse[coarse.seed.isin(common)]
        fine = fine[fine.seed.isin(common)]
        for threshold in THRESHOLDS:
            result = pair_stats(fine, coarse, f"debris_ge_{threshold:g}_m", rng)
            result.update(cap_s=62500, reference_cap_s=15625, threshold_m=threshold)
            step_comparisons.append(result)
    pd.DataFrame(step_comparisons).to_csv(
        DATA / "full_nonleaping_step_comparisons.csv", index=False
    )
    return frame, pending


def conditional_plot(path, value, low, high, output, band):
    table = pd.read_csv(path)
    if table.empty:
        return
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 4.6), layout="constrained")
    for row, year in enumerate([100, 150]):
        for col, threshold in enumerate([0.001, 0.1]):
            ax = axes[row, col]
            for cap, color, marker in [
                (62500.0, "#176a9b", "o"),
                (15625.0, "#bd501b", "s"),
            ]:
                group = table[
                    (table.checkpoint_year == year)
                    & (table.threshold_m == threshold)
                    & (table.cap_s == cap)
                ].sort_values("epsilon", ascending=False)
                if group.empty:
                    continue
                center = 100 * group[value].to_numpy()
                lo = 100 * group[low].to_numpy()
                hi = 100 * group[high].to_numpy()
                ax.errorbar(
                    group.epsilon,
                    center,
                    yerr=[center - lo, hi - center],
                    fmt=marker + "-",
                    ms=4,
                    capsize=3,
                    color=color,
                    label=f"{cap:,.0f} s",
                )
            ax.axhspan(-band, band, color="#c5dfcc", alpha=0.35)
            ax.axhline(0, color=".4", lw=0.8)
            ax.set_xscale("log")
            ax.invert_xaxis()
            ax.grid(alpha=0.15)
            ax.set_title(
                f"Year-{year} state\n"
                + ("$L\\geq1$ mm" if threshold == 0.001 else "$L\\geq10$ cm"),
                fontsize=10,
            )
            if row == 1:
                ax.set_xlabel(r"Exposure guard $\epsilon$", fontsize=10)
            if col == 0:
                ax.set_ylabel("Mean difference (%)")
    axes[0, 0].legend(frameon=False, fontsize=8)
    fig.savefig(FIG / output, dpi=300, bbox_inches="tight")
    plt.close(fig)


def full_plot(frame):
    if frame.empty:
        return
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 3.2), layout="constrained")
    rng = np.random.default_rng(20261224)
    for ax, threshold, title in zip(
        axes, [0.001, 0.1], [r"(a) Debris $L\geq1$ mm", r"(b) Debris $L\geq10$ cm"]
    ):
        for mode, offset, color, marker in [
            ("individual", -0.09, "#176a9b", "o"),
            ("tau", 0.09, "#bd501b", "s"),
        ]:
            for x, cap in enumerate([62500.0, 15625.0]):
                values = frame[(frame["mode"] == mode) & (frame.cap_s == cap)][
                    f"debris_ge_{threshold:g}_m"
                ].to_numpy()
                if len(values) < 2:
                    continue
                means = values[
                    rng.integers(len(values), size=(20000, len(values)))
                ].mean(axis=1)
                lo, hi = np.quantile(means, [0.025, 0.975])
                mean = values.mean()
                ax.errorbar(
                    x + offset,
                    mean,
                    yerr=[[mean - lo], [hi - mean]],
                    fmt=marker,
                    color=color,
                    ms=5,
                    capsize=4,
                    label=mode.capitalize() if x == 0 else None,
                )
        ax.set_xticks([0, 1], ["62,500", "15,625"])
        ax.set_xlabel("Maximum timestep (s)")
        ax.set_title(title)
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_yscale("log")
    axes[0].set_ylabel("Final population mean")
    axes[0].legend(frameon=False, fontsize=8)
    fig.savefig(FIG / "full_leaping_equivalence.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def step_plot():
    path = DATA / "nonleaping_step_comparisons.csv"
    if not path.exists() or path.stat().st_size < 5:
        return
    table = pd.read_csv(path)
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 4.6), layout="constrained")
    for row, year in enumerate([100, 150]):
        for col, threshold in enumerate([0.001, 0.1]):
            ax = axes[row, col]
            group = table[
                (table.checkpoint_year == year) & (table.threshold_m == threshold)
            ].sort_values("cap_s", ascending=False)
            if not group.empty:
                center = 100 * group.scaled_increment_difference.to_numpy()
                lo = 100 * group.increment_ci95_low.to_numpy()
                hi = 100 * group.increment_ci95_high.to_numpy()
                ax.errorbar(
                    group.cap_s,
                    center,
                    yerr=[center - lo, hi - center],
                    fmt="o-",
                    ms=4,
                    color="#176a9b",
                    capsize=3,
                )
            ax.axhline(0, color=".4", lw=0.8)
            ax.set_xscale("log", base=2)
            ax.set_xlim(70000, 6500)
            ax.set_xticks(
                [62500, 31250, 15625, 7812.5], ["62,500", "31,250", "15,625", "7,812.5"]
            )
            ax.tick_params(axis="x", labelsize=8)
            ax.grid(alpha=0.15)
            ax.set_title(
                f"Year-{year} state; "
                + (r"$L\geq1$ mm" if threshold == 0.001 else r"$L\geq10$ cm")
            )
            if row == 1:
                ax.set_xlabel("Maximum timestep (s)")
            if col == 0:
                ax.set_ylabel("Mean change difference (%)")
    fig.savefig(
        FIG / "nonleaping_timestep_convergence.png", dpi=300, bbox_inches="tight"
    )
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    DATA.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)
    conditional, pending_cond = conditional_outputs()
    full, pending_full = full_outputs()
    before = read(RAW / "source_before.json")
    changed = [
        name
        for name, value in before.items()
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != value
    ]
    assert not changed, changed
    validation = dict(
        conditional_completed_replicates=len(conditional),
        full_completed_runs=len(full),
        pending_conditional=pending_cond,
        pending_full=pending_full,
        changed_machinery=[],
        source_files_checked=len(before),
    )
    (HERE / "validation.json").write_text(json.dumps(validation, indent=2) + "\n")
    print(
        json.dumps({k: v for k, v in validation.items() if not k.startswith("pending")})
    )
    print(
        f"Pending: {len(pending_cond)} conditional cells, {len(pending_full)} complete trajectories"
    )
    if (pending_cond or pending_full) and not args.partial:
        raise SystemExit("The study is still running; no complete-study claims.")
    plt.rcParams.update({"font.family": "serif", "font.size": 9, "axes.titlesize": 10})
    contrasts = DATA / "conditional_tau_comparisons.csv"
    if contrasts.exists() and contrasts.stat().st_size > 5:
        conditional_plot(
            contrasts,
            "relative_mean_difference",
            "ratio_ci95_low",
            "ratio_ci95_high",
            "conditional_endpoint_equivalence.png",
            5,
        )
        conditional_plot(
            contrasts,
            "scaled_increment_difference",
            "increment_ci95_low",
            "increment_ci95_high",
            "conditional_increment_equivalence.png",
            10,
        )
    full_plot(full)
    step_plot()
    if not pending_cond and not pending_full:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "reports/final_analysis_20261221/launch.py"),
                str(HERE / "sampling_benchmark.py"),
            ],
            cwd=ROOT,
            check=True,
        )


if __name__ == "__main__":
    main()
