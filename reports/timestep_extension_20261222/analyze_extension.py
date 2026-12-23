"""Validate saved outputs and prepare the expanded timestep figure (no runs)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = ROOT / "results/timestep_extension_20261222"
DATA = HERE / "data"
FIG = HERE / "figures"
YEAR = 31557600.0
THRESHOLDS = [0.001, 0.01, 0.1]
BINS = ["0.001_to_0.01", "0.01_to_0.1", "0.1_to_1", "1_to_10", "10_to_100"]


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def endpoint(folder):
    meta = json.loads((folder / "metadata.json").read_text())
    assert meta["status"] == "complete", folder
    summary = json.loads((folder / "summary.json").read_text())
    if isinstance(summary, list):
        summary = summary[0]
    cap = int(meta["core_config"]["dt_max"])
    env = pd.read_csv(folder / "environment.csv")
    assert env.time_s.is_monotonic_increasing
    assert env.time_s.iloc[-1] == 150 * YEAR
    late = env[env.time_s > 100 * YEAR]
    assert np.count_nonzero(env.time_s == 100 * YEAR) == 1
    late_start = env.loc[env.time_s == 100 * YEAR].iloc[0]
    final = env.iloc[-1]
    categories = [
        f"{kind}_{pair}_events"
        for pair in [
            "active_active",
            "active_derelict",
            "active_debris",
            "derelict_derelict",
            "derelict_debris",
            "debris_debris",
        ]
        for kind in ["catastrophic", "noncatastrophic"]
    ]
    scheduled = int(env.collision_events.sum())
    skipped = int(env.skipped_events.sum())
    processed = int(env[categories].to_numpy().sum())
    assert scheduled - skipped == processed
    intact = [
        c
        for c in categories
        if c.startswith("catastrophic_") and "debris_debris" not in c
    ]
    np.testing.assert_array_equal(
        env[intact].sum(axis=1), env.catastrophic_intact_events
    )
    row = dict(
        seed=int(summary["seed"]),
        cap_s=cap,
        growth_years=50,
        pmd=0.9,
        end_year=150,
        variant=summary["variant"],
        collision_tau_enabled=bool(meta["collision_config"]["hybrid"]),
        bulk_fragmentation_enabled=bool(meta["fragmentation_config"]["hybrid"]),
        wall_s=float(summary["wall_s"]),
        scheduled_events=scheduled,
        skipped_events=skipped,
        classified_processed_events=processed,
        late_catastrophic_intact_events=int(late.catastrophic_intact_events.sum()),
        source_directory=str(folder.relative_to(ROOT)),
    )
    assert row["bulk_fragmentation_enabled"]
    row["late_catastrophic_intact_rate_per_year"] = (
        row["late_catastrophic_intact_events"] / 50
    )
    for i, threshold in enumerate(THRESHOLDS):
        key = f"debris_ge_{threshold:g}_m"
        assert int(final[key]) == int(summary[key])
        row[key] = int(final[key])
        row[key + "_late_net_per_year"] = (int(final[key]) - int(late_start[key])) / 50
        total = 0
        for process in ["fragmentation", "atmosphere", "sourcesink"]:
            columns = [f"{process}_delta_debris_{b}_m_count" for b in BINS[i:]]
            change = int(late[columns].to_numpy().sum())
            row[key + "_late_" + process + "_net"] = change
            total += change
        assert total == int(final[key]) - int(late_start[key])
        assert row[key + "_late_sourcesink_net"] == 0
    mass_columns = [f"{p}_mass_kg" for p in ["active", "derelict", "debris"]]
    observed = env[mass_columns].to_numpy()
    deltas = sum(
        env[[f"{process}_delta_{c}" for c in mass_columns]].to_numpy()
        for process in ["sourcesink", "fragmentation", "atmosphere"]
    )
    residual = observed - observed[0] - np.cumsum(deltas, axis=0)
    row["maximum_mass_ledger_residual_kg"] = float(np.abs(residual).max())
    np.testing.assert_allclose(residual, 0, atol=1e-4)
    assert (
        (
            env[
                ["active_count", "derelict_count"]
                + [f"debris_{b}_m_count" for b in BINS]
            ]
            >= 0
        )
        .all()
        .all()
    )
    states = 0
    for path in folder.glob("state_year_*.npz"):
        with np.load(path) as state:
            for name in ["active_counts", "derelict_counts", "debris_counts"]:
                assert np.all(state[name] >= 0)
            for name in [
                "active_total_mass_kg",
                "derelict_total_mass_kg",
                "debris_total_mass_kg",
            ]:
                assert np.isfinite(state[name]).all() and (state[name] >= -1e-8).all()
        states += 1
    row["saved_states_checked"] = states
    diagnostics = folder / "numerical_diagnostics.json"
    if diagnostics.exists():
        observed = json.loads(diagnostics.read_text())
        leaped = int(observed["collision_leaped_events"])
        assert 0 <= leaped <= scheduled
        row["collision_leaped_events"] = leaped
        row["collision_leaped_fraction"] = leaped / scheduled if scheduled else 0.0
        if not row["collision_tau_enabled"]:
            assert leaped == 0
    else:
        row["collision_leaped_events"] = None
        row["collision_leaped_fraction"] = None
    if folder.is_relative_to(RAW):
        reference = json.loads(
            (
                ROOT
                / "results/final_analysis_20261221/cases/numerics_half_timestep_g50_p0.9_s42/metadata.json"
            ).read_text()
        )
        core = dict(meta["core_config"])
        core["dt_max"] = reference["core_config"]["dt_max"]
        assert core == reference["core_config"]
        assert meta["fragmentation_config"] == reference["fragmentation_config"]
        collision = dict(meta["collision_config"])
        collision["hybrid"] = reference["collision_config"]["hybrid"]
        assert collision == reference["collision_config"]
        for rel, value in reference["sha256"].items():
            if rel.startswith(("src/", "data/raw/")):
                assert meta["sha256"][rel] == value
        assert meta["collision_config"]["module_name"] == "tools.collision.full"
        assert meta["fragmentation_config"]["module_name"] == "tools.fragmentation.full"
        # Initial conditions must agree with the same-seed archived baseline.
        original = (
            ROOT
            / f"results/experiments/growth_1796258060810452000/linear_g50_pmd0.9_seed{row['seed']}_baseline/environment.csv"
        )
        initial = pd.read_csv(original, nrows=1)
        columns = ["active_count", "derelict_count"] + [
            f"debris_{b}_m_count" for b in BINS
        ]
        np.testing.assert_array_equal(env[columns].iloc[0], initial[columns].iloc[0])
        np.testing.assert_allclose(
            env[mass_columns].iloc[0], initial[mass_columns].iloc[0], rtol=1e-13
        )
    return row


def statistics(frame):
    rows = []
    rng = np.random.default_rng(20261222)
    for (cap, tau), group in frame.groupby(
        ["cap_s", "collision_tau_enabled"], sort=False
    ):
        for threshold in [0.001, 0.1]:
            values = group[f"debris_ge_{threshold:g}_m"].to_numpy()
            draws = values[rng.integers(0, len(values), size=(20000, len(values)))]
            median_ci = np.quantile(np.median(draws, axis=1), [0.025, 0.975])
            mean_ci = np.quantile(draws.mean(axis=1), [0.025, 0.975])
            rows.append(
                dict(
                    cap_s=cap,
                    collision_tau_enabled=bool(tau),
                    threshold_m=threshold,
                    n=len(values),
                    final_mean=float(values.mean()),
                    final_median=float(np.median(values)),
                    final_p10=float(np.quantile(values, 0.1)),
                    final_p90=float(np.quantile(values, 0.9)),
                    final_min=int(values.min()),
                    final_max=int(values.max()),
                    median_bootstrap95_low=float(median_ci[0]),
                    median_bootstrap95_high=float(median_ci[1]),
                    mean_bootstrap95_low=float(mean_ci[0]),
                    mean_bootstrap95_high=float(mean_ci[1]),
                )
            )
    return pd.DataFrame(rows)


def main_plot(frame):
    plt.rcParams.update({"font.family": "serif", "font.size": 10, "axes.titlesize": 11})
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.9), layout="constrained")
    caps = [62500, 31250, 15625]
    for ax, threshold, title in zip(
        axes, [0.001, 0.1], [r"(a) Debris $L\geq1$ mm", r"(b) Debris $L\geq10$ cm"]
    ):
        for x, cap, color in zip(range(3), caps, ["#176a9b", "#bd501b", "#36815f"]):
            values = (
                frame[frame.cap_s == cap]
                .sort_values("seed")[f"debris_ge_{threshold:g}_m"]
                .to_numpy()
            )
            lo, med, hi = np.quantile(values, [0.1, 0.5, 0.9])
            ax.scatter(
                x + np.linspace(-0.13, 0.13, len(values)),
                values,
                s=19,
                color=color,
                alpha=0.65,
                zorder=3,
            )
            ax.errorbar(
                x,
                med,
                yerr=[[med - lo], [hi - med]],
                fmt="D",
                color="black",
                markersize=4,
                capsize=4,
                lw=1.2,
                zorder=4,
            )
        ax.set_xticks(range(3), ["62,500", "31,250", "15,625"])
        ax.set_xlim(-0.4, 2.4)
        ax.set_xlabel("Maximum timestep (s)")
        ax.set_title(title)
        ax.grid(axis="y", alpha=0.2)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_yscale("log")
    axes[0].set_ylabel("Final debris count")
    axes[1].yaxis.set_major_formatter(FuncFormatter(lambda v, p: f"{v / 1000:g}k"))
    fig.savefig(FIG / "timestep_sensitivity.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


CAPTION = r"""\caption{Final debris counts at year 150 for 50 launch years followed
by 100 no-launch years, with 90\% PMD. Maximum adaptive timesteps are
62,500, 31,250, and 15,625 s, with ten realizations (seeds 42--51) at each
cap using the full optimized backend, including guarded collision tau
leaping. Coloured dots show individual endpoints; black diamonds show
medians and whiskers show 10th--90th sample percentiles. The $L\geq1$ mm
axis is logarithmic; the $L\geq10$ cm axis is linear, with k denoting
thousands. These whiskers describe realization spread, rather than
confidence intervals or an estimate of systematic timestep error.}"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    DATA.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)
    baseline = pd.read_csv(
        ROOT / "reports/final_analysis_20261221/tables/baseline_per_run.csv"
    )
    folders = [ROOT / p for p in baseline[baseline.growth_years == 50].source_directory]
    folders += [
        ROOT
        / f"results/final_analysis_20261221/cases/numerics_{variant}_g50_p0.9_s{seed}"
        for variant in ["half_timestep", "quarter_timestep"]
        for seed in [42, 43, 44]
    ]
    # Only 90% PMD is part of this numerical refinement experiment.
    folders = [p for p in folders if "pmd0.9_seed" in str(p) or "/cases/" in str(p)]
    missing = []
    for case in json.loads((RAW / "plan.json").read_text()):
        folder = RAW / "cases" / case["id"]
        meta = folder / "metadata.json"
        if meta.exists() and json.loads(meta.read_text()).get("status") == "complete":
            folders.append(folder)
        else:
            missing.append(case["id"])
    if missing and not args.partial:
        raise SystemExit(
            f"Incomplete planned runs ({len(missing)}); no complete-study publication."
        )
    frame = pd.DataFrame([endpoint(folder) for folder in folders])
    assert not frame.duplicated(["cap_s", "collision_tau_enabled", "seed"]).any()
    full = frame[frame.collision_tau_enabled].sort_values(
        ["cap_s", "seed"], ascending=[False, True]
    )
    controls = frame[~frame.collision_tau_enabled].sort_values(
        ["cap_s", "seed"], ascending=[False, True]
    )
    frame.to_csv(DATA / "all_endpoints.csv", index=False)
    full.to_csv(DATA / "numerical_endpoints.csv", index=False)
    controls.to_csv(DATA / "tau_control_endpoints.csv", index=False)
    stats = statistics(full)
    stats.to_csv(DATA / "numerical_summary.csv", index=False)
    comparison = pd.concat(
        [full[(full.seed <= 44) & full.cap_s.isin([62500, 15625])], controls]
    )
    statistics(comparison).to_csv(DATA / "tau_control_summary.csv", index=False)
    before = json.loads((RAW / "source_before.json").read_text())
    changed = [name for name, value in before.items() if sha(ROOT / name) != value]
    assert not changed, changed
    write_json(
        HERE / "validation.json",
        dict(
            completed_endpoints=len(frame),
            pending=missing,
            source_files_checked=len(before),
            changed_source_files=changed,
            scheduled_event_budget_residual=0,
            exact_late_count_budgets=True,
            skipped_events_total=int(frame.skipped_events.sum()),
            maximum_mass_ledger_residual_kg=float(
                frame.maximum_mass_ledger_residual_kg.max()
            ),
            saved_state_files_checked=int(frame.saved_states_checked.sum()),
        ),
    )
    (HERE / "timestep_sensitivity_caption.tex").write_text(CAPTION + "\n")
    print(
        stats[
            [
                "cap_s",
                "threshold_m",
                "n",
                "final_mean",
                "final_median",
                "final_p10",
                "final_p90",
                "final_min",
                "final_max",
            ]
        ].to_string(index=False)
    )
    if (full.groupby("cap_s").size() == 10).all() and len(full) == 30:
        main_plot(full)
    elif args.publish:
        raise SystemExit("Publication requires all ten seeds at every timestep cap.")
    if args.publish:
        pack = ROOT / "reports/paper_figure_inputs_20261222"
        previous = HERE / "previous"
        previous.mkdir(exist_ok=True)
        old = pack / "source/timestep_sensitivity.png"
        if not (previous / "timestep_sensitivity_3seed.png").exists():
            shutil.copy2(old, previous / "timestep_sensitivity_3seed.png")
        shutil.copy2(FIG / "timestep_sensitivity.png", old)
        for name in [
            "numerical_endpoints.csv",
            "numerical_summary.csv",
            "tau_control_endpoints.csv",
            "tau_control_summary.csv",
        ]:
            shutil.copy2(DATA / name, pack / "source" / name)
        shutil.copy2(
            HERE / "timestep_sensitivity_caption.tex",
            pack / "source/timestep_sensitivity_caption.tex",
        )
        tex = pack / "data_results_figures.tex"
        text = tex.read_text()
        pattern = r"(\\includegraphics\[[^\]]*\]\{source/timestep_sensitivity\.png\}\s*)\\caption\{.*?(\s*\\label\{fig:results-timestep-sensitivity\})"
        updated, count = re.subn(
            pattern, lambda m: m.group(1) + CAPTION + m.group(2), text, flags=re.S
        )
        assert count == 1
        tex.write_text(updated)
        with zipfile.ZipFile(
            pack.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED
        ) as archive:
            for path in sorted(pack.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(pack))
        print("Updated the PNG, caption, supporting CSVs, and source ZIP.")


if __name__ == "__main__":
    main()
