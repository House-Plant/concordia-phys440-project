"""Reproducible study driver using only the existing full production backend.

Invoke through launch.py. All configs, telemetry and outputs are study-local.
Simulation code and existing report/slides are never rewritten by this driver.
"""

import argparse
import csv
import hashlib
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from common import (
    YEAR,
    ExperimentRecorder,
    config_values,
    endpoint_summary,
    inventory,
    write_config,
    write_json,
)

from tools.core.controller import PROJECT_ROOT, controller

OUT = PROJECT_ROOT / "results/final_analysis_20261221"
HERE = Path(__file__).resolve().parent

NUMERICS = {
    "half_timestep": {"dt_max": 31250.0},
    "quarter_timestep": {"dt_max": 15625.0},
    "tight_leap": {"leap_epsilon": 0.0025},
    "double_response_samples": {"response_samples": 65536},
    "double_response_resolution": {"response_resolution": 128},
    "other_response_seed": {"response_seed": 732},
}
PHYSICAL = {
    "half_density": {"density_scale": 0.5},
    "double_density": {"density_scale": 2.0},
    "speed_8kms": {"speed": 8000.0},
    "speed_12kms": {"speed": 12000.0},
    "lifetime_5yr": {"operational_lifetime_years": 5},
    "lifetime_30yr": {"operational_lifetime_years": 30},
    "avoidance_95pct": {"active_inactive_avoidance": 0.95},
    "avoidance_100pct": {"active_inactive_avoidance": 1.0},
    "half_small_background": {"background_scale": 0.5},
    "double_small_background": {"background_scale": 2.0},
    "no_debris_debris": {"debris_debris": False},
    "no_disabling": {"disable_probability_active": 0.0},
}
GRIDS = {
    "shell_25km": {"shell_width_m": 25000.0},
    "shell_100km": {"shell_width_m": 100000.0},
    "half_age_cells": {"age_width_years": 0.5},
}


class StudyRecorder(ExperimentRecorder):
    def __init__(self, *args, **kwargs):
        self.region_started = False
        super().__init__(*args, **kwargs)

    def _write_snapshot(self, state, dt, collisions):
        super()._write_snapshot(state, dt, collisions)
        counts = state.debris_counts.sum(2)
        rows = []
        for low, high in ((300, 400), (500, 600), (1100, 1300)):
            select = (state.shell_edges_m[:-1] >= low * 1000) & (
                state.shell_edges_m[1:] <= high * 1000
            )
            row = dict(
                year=state.time / YEAR,
                region=f"{low}-{high}km",
                active_count=int(state.active_counts[select].sum()),
                derelict_count=int(state.derelict_counts[select].sum()),
                debris_mass_kg=float(state.debris_total_mass_kg[select].sum()),
            )
            for threshold in (0.001, 0.01, 0.1):
                bins = state.length_edges_m[:-1] >= threshold
                row[f"debris_ge_{threshold:g}_m"] = int(counts[select][:, bins].sum())
            rows.append(row)
        path = self.budget_path.parent / "regions.csv"
        with path.open("a", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            if not self.region_started:
                writer.writeheader()
                self.region_started = True
            writer.writerows(rows)


def save_state(sim, path):
    state = sim.state
    keys = [
        "active_counts",
        "derelict_counts",
        "debris_counts",
        "active_total_mass_kg",
        "derelict_total_mass_kg",
        "debris_total_mass_kg",
        "shell_edges_m",
        "age_edges",
        "length_edges_m",
        "area_to_mass_edges_m2_per_kg",
        "relative_speed_m_s",
        "atmospheric_density_kg_m3",
    ]
    np.savez_compressed(path, time=state.time, **{k: getattr(state, k) for k in keys})


def run_one(case):
    start = time.perf_counter()
    directory = OUT / "cases" / case["id"]
    directory.mkdir(parents=True)
    settings = case.get("settings", {})
    growth = case.get("growth_years", 50)
    end = case.get("end_year", growth + 100)
    pmd = case.get("pmd", 0.9)
    scenario = case.get("scenario", "linear")
    seed = case["seed"]
    source = {k: settings[k] for k in ("operational_lifetime_years",) if k in settings}
    growth_path = write_config(
        directory / "growth_config.py",
        f"tools.sourcesink.config.{scenario}_config",
        pmd_compliance_fraction=pmd,
        **source,
    )
    nfl_path = write_config(
        directory / "nfl_config.py",
        "tools.sourcesink.config.none_config",
        pmd_compliance_fraction=pmd,
        **source,
    )
    core_path = write_config(
        directory / "core_config.py",
        "tools.core.config.full_config",
        **{k: settings[k] for k in ("dt_max",) if k in settings},
    )
    extra = ""
    if "shell_width_m" in settings:
        extra += f"shell_edges_m = np.arange(200e3, 2000e3 + 1, {settings['shell_width_m']!r})\n"
        extra += "shell_midpoints_m = (shell_edges_m[:-1] + shell_edges_m[1:]) / 2\n"
        extra += (
            "shell_volumes_m3 = 4*np.pi/3*np.diff((earth_radius_m+shell_edges_m)**3)\n"
        )
        extra += "relative_speed_m_s = np.full(len(shell_midpoints_m), 10000.0)\n"
        extra += "atmospheric_density_kg_m3 = atmospheric_reference_density_kg_m3*(atmospheric_reference_altitude_m/shell_midpoints_m)**atmospheric_density_power\n"
    if "age_width_years" in settings:
        width = settings["age_width_years"]
        extra += (
            f"age_edges = np.arange(0, 100 + {width!r}, {width!r}) * 365.25*86400\n"
        )
        extra += "time_bin_count = len(age_edges)-1\ntime_bin_width = float(age_edges[1]-age_edges[0])\n"
    if "density_scale" in settings:
        extra += f"atmospheric_density_kg_m3 = atmospheric_density_kg_m3 * {settings['density_scale']!r}\n"
    if "speed" in settings:
        extra += f"relative_speed_m_s = np.full(len(shell_midpoints_m), {settings['speed']!r})\n"
    with Path(core_path).open("a") as stream:
        stream.write(extra)
    collision_keys = ("leap_epsilon", "active_inactive_avoidance", "debris_debris")
    collision_path = write_config(
        directory / "collision_config.py",
        "tools.collision.config.full_config",
        **{k: settings[k] for k in collision_keys if k in settings},
    )
    fragmentation_path = write_config(
        directory / "fragmentation_config.py",
        "tools.fragmentation.config.full_config",
        **{
            k: v
            for k, v in settings.items()
            if k.startswith("response_") or k == "disable_probability_active"
        },
    )
    recorder_path = write_config(
        directory / "recorder_config.py",
        "tools.recorder.config.full_config",
        output_path=str(directory / "simulation.csv"),
        record_interval_seconds=YEAR,
    )
    sim = controller(
        core_path,
        seed=seed,
        overload_sourcesink_config_path=growth_path,
        overload_collision_config_path=collision_path,
        overload_fragmentation_config_path=fragmentation_path,
        overload_recorder_config_path=recorder_path,
    )
    if "background_scale" in settings:
        state = sim.state
        mask = state.length_edges_m[1:] <= 0.1
        previous = state.debris_counts[:, mask].copy()
        counts = np.rint(previous * settings["background_scale"]).astype(np.int64)
        masses = state.debris_total_mass_kg[:, mask]
        state.debris_total_mass_kg[:, mask] = masses * np.divide(
            counts, previous, out=np.zeros_like(masses), where=previous > 0
        )
        state.debris_counts[:, mask] = counts
    recorder = StudyRecorder(sim.recorder.config, sim, directory, growth)
    sim.recorder = sim.state.recorderModule = recorder
    paths = (
        list((PROJECT_ROOT / "src/tools").rglob("*.py"))
        + list((PROJECT_ROOT / "data/raw").rglob("*.csv"))
        + list(HERE.glob("*.py"))
    )
    meta = dict(
        case=case,
        status="running",
        import_shim="np supplied while loading unchanged physical.py",
        core_config=config_values(sim.config),
        collision_config=config_values(sim.collision.config),
        fragmentation_config=config_values(sim.fragmentation.config),
        growth_config=config_values(sim.sourcesink.config),
        sha256={
            str(p.relative_to(PROJECT_ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths
        },
    )
    write_json(directory / "metadata.json", meta)
    steps = 0
    next_report = start + 20
    targets = sorted(set([growth, max(growth, end - 50), end]))
    if growth == end:
        targets = [max(0, end - 50), end]
    elif scenario == "none" and growth == 0 and end == 150:
        targets = sorted(set(targets + [80, 130]))
    try:
        for target in targets:
            while sim.state.time < target * YEAR:
                budget = 1200 if case["variant"] == "quarter_timestep" else 480
                if time.perf_counter() - start > case.get("max_wall_s", budget):
                    raise TimeoutError(
                        "Pilot budget exceeded; trajectory explicitly incomplete"
                    )
                sim.step(time_remaining=target * YEAR - sim.state.time)
                steps += 1
                if time.perf_counter() > next_report:
                    print(
                        json.dumps(
                            dict(
                                id=case["id"],
                                year=sim.state.time / YEAR,
                                wall_s=time.perf_counter() - start,
                            )
                        ),
                        flush=True,
                    )
                    next_report = time.perf_counter() + 20
            recorder.finish(sim.state)
            save_state(sim, directory / f"state_year_{target:g}.npz")
            if target == growth and growth < end:
                del sim.sourcesink.step
                sim.module_swap(overload_sourcesink_config_path=nfl_path)
                recorder.observe("sourcesink")
                assert sim.sourcesink.pmd_compliance_fraction == pmd
                meta["nfl_config"] = config_values(sim.sourcesink.config)
        summary = dict(
            scenario=scenario,
            growth_years=growth,
            pmd=pmd,
            seed=seed,
            variant=case["variant"],
            suite=case["suite"],
            wall_s=time.perf_counter() - start,
            steps=steps,
            **endpoint_summary(recorder, end),
        )
        if growth == end:
            # No launch cessation occurred. Report the final 50 years of the
            # continuing-source run, and leave NFL ratios explicitly absent.
            late_start = next(
                row for row in recorder.history if row["time_s"] == (end - 50) * YEAR
            )
            final = recorder.history[-1]
            window = [
                row for row in recorder.history if row["time_s"] > late_start["time_s"]
            ]
            summary.update(
                late_window_years=50,
                late_catastrophic_intact_events=sum(
                    row["catastrophic_intact_events"] for row in window
                ),
                late_collision_events=sum(row["collision_events"] for row in window),
            )
            for threshold in (0.001, 0.01, 0.1):
                key = f"debris_ge_{threshold:g}_m"
                summary[f"{key}_nfl_growth_factor"] = None
                summary[f"{key}_late_change_per_year"] = (
                    final[key] - late_start[key]
                ) / 50
                bins = [
                    name
                    for name, lower in zip(
                        recorder.count_names[2:], sim.state.length_edges_m[:-1]
                    )
                    if lower >= threshold
                ]
                for process in ("fragmentation", "atmosphere"):
                    summary[f"{key}_late_{process}_net_change"] = sum(
                        row[f"{process}_delta_{name}"]
                        for row in window
                        for name in bins
                    )
        write_json(directory / "summary.json", summary)
        meta.update(status="complete", wall_s=summary["wall_s"], steps=steps)
        print(json.dumps(summary), flush=True)
    except Exception as error:
        meta.update(status="failed", error_type=type(error).__name__, error=str(error))
        raise
    finally:
        meta.update(
            wall_s=time.perf_counter() - start, reached_year=sim.state.time / YEAR
        )
        write_json(directory / "metadata.json", meta)
        executor = getattr(sim.fragmentation, "_executor", None)
        if executor:
            executor.shutdown()
        recorder.simulation = None


def matrix():
    cases = []

    def add(suite, variant="baseline", seed=42, **kw):
        case = dict(suite=suite, variant=variant, seed=seed, **kw)
        case["id"] = (
            f"{suite}_{variant}_g{kw.get('growth_years', 50):g}_p{kw.get('pmd', 0.9):g}_s{seed}"
        )
        cases.append(case)

    # First, directly reproduce every physical condition used in the slides.
    for seed in (42,):
        for g in (30, 50):
            for p in (0.9, 0.95, 0.99):
                add("growth", seed=seed, growth_years=g, pmd=p)
    for variant, settings in NUMERICS.items():
        for seed in (42, 43, 44):
            add("numerics", variant, seed, settings=settings)
    for variant, settings in PHYSICAL.items():
        add("physics", variant, settings=settings)
    for variant, settings in GRIDS.items():
        add("grid", variant, settings=settings)
    for seed in (42, 43, 44):
        add("no_launch", seed=seed, scenario="none", growth_years=0, end_year=150)
    for scenario in ("constant", "moderate", "high"):
        add("launch", scenario, scenario=scenario)
    for seed in (42,):
        add(
            "continuous", seed=seed, scenario="constant", growth_years=200, end_year=200
        )
    return cases


def orchestrate():
    OUT.mkdir(exist_ok=True)
    cases = matrix()
    write_json(OUT / "plan.json", cases)
    # Preserve the initial working-tree state and every pre-existing tracked file.
    manifest = OUT / "original_files_sha256.json"
    if not manifest.exists():
        tracked = (
            subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
        )
        hashes = {
            p: hashlib.sha256((PROJECT_ROOT / p).read_bytes()).hexdigest()
            for p in tracked
            if p and (PROJECT_ROOT / p).is_file()
        }
        # The user's renamed report is currently untracked; preserve it too.
        for pattern in ("reports/PHYS_440_Kessler_Syndrome_Final_Project_Report/*",):
            for path in PROJECT_ROOT.glob(pattern):
                if path.is_file():
                    hashes[str(path.relative_to(PROJECT_ROOT))] = hashlib.sha256(
                        path.read_bytes()
                    ).hexdigest()
        write_json(manifest, hashes)
        (OUT / "initial_git_status.txt").write_bytes(
            subprocess.check_output(["git", "status", "--short", "--branch"])
        )
    statuses = []
    start = time.perf_counter()
    pending = []
    for i, case in enumerate(cases):
        directory = OUT / "cases" / case["id"]
        summary = directory / "summary.json"
        if summary.exists():
            statuses.append(dict(id=case["id"], status="complete", reused=True))
            continue
        if directory.exists():
            statuses.append(dict(id=case["id"], status="existing_incomplete"))
            continue
        pending.append((i, case))

    def execute(item):
        i, case = item
        print(
            f"CASE {i + 1}/{len(cases)} {case['id']} elapsed={time.perf_counter() - start:.1f}s",
            flush=True,
        )
        case_path = OUT / f"case_{case['id']}.json"
        with case_path.open("w") as stream:
            json.dump(case, stream)
        with (OUT / f"{case['id']}.log").open("w") as log:
            result = subprocess.run(
                [
                    str(PROJECT_ROOT / ".venv/bin/python"),
                    "-u",
                    str(HERE / "launch.py"),
                    str(HERE / "run_study.py"),
                    "--case",
                    str(case_path),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        summary = OUT / "cases" / case["id"] / "summary.json"
        status = "complete" if summary.exists() and result.returncode == 0 else "failed"
        return dict(id=case["id"], status=status, returncode=result.returncode)

    # Two process-isolated trajectories: no shared state or RNG. The pilot's
    # resident set was ~250 MB and memory_pressure reported ample free memory.
    # Response caches use the existing atomic-write implementation. Four shell
    # workers remain configured within each production simulation.
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(execute, item) for item in pending]
        for future in as_completed(futures):
            statuses.append(future.result())
            write_json(OUT / "status.json", statuses)
            complete = [
                json.loads(p.read_text())
                for p in sorted((OUT / "cases").glob("*/summary.json"))
            ]
            if complete:
                with (OUT / "summary.csv").open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=complete[0])
                    writer.writeheader()
                    writer.writerows(complete)
    write_json(
        OUT / "completed.json",
        dict(wall_s=time.perf_counter() - start, statuses=statuses),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=Path)
    args = parser.parse_args()
    if args.case:
        run_one(json.loads(args.case.read_text()))
    else:
        orchestrate()
