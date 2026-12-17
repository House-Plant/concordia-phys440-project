"""Shared runner for the standalone research experiments in this directory.

Observation only: use the existing controller, source configurations and shell
recorder. Process budgets measure inventories before/after the original calls;
they make no random draws. Numerical variants are explicit experiment inputs.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from time import perf_counter, time_ns
from types import ModuleType

import numpy as np

from tools.core.controller import PROJECT_ROOT, controller
from tools.recorder.recorder import RecorderModule as ShellRecorder

YEAR = 365.25 * 86400
PAIRS = (
    "active-active",
    "active-derelict",
    "active-debris",
    "derelict-derelict",
    "derelict-debris",
    "debris-debris",
)
COUNTERS = (
    "collisions",
    "skipped_events",
    "disabled_satellites",
    "destroyed_active",
    "destroyed_derelict",
    "destroyed_debris",
    "fragments_added",
    "satellite_crater_mass_kg",
    "fragment_mass_added_kg",
    "bulk_breakups",
)


def inventory(state):
    """Whole-environment counts (int64) and tracked masses (float64)."""
    counts = np.array(
        [
            state.active_counts.sum(),
            state.derelict_counts.sum(),
            *state.debris_counts.sum(axis=(0, 2)),
        ],
        dtype=np.int64,
    )
    masses = np.array(
        [
            state.active_total_mass_kg.sum(),
            state.derelict_total_mass_kg.sum(),
            state.debris_total_mass_kg.sum(),
        ]
    )
    return counts, masses


class ExperimentRecorder(ShellRecorder):
    """Keep the normal shell CSV and add a compact interval-budget CSV."""

    def __init__(self, config, simulation, directory, growth_years):
        super().__init__(config)
        self.simulation = simulation
        self.growth_years = growth_years
        self.budget_path = directory / "environment.csv"
        self.history = []
        state = simulation.state
        self.count_names = ["active_count", "derelict_count"] + [
            f"debris_{lo:g}_to_{hi:g}_m_count"
            for lo, hi in zip(state.length_edges_m[:-1], state.length_edges_m[1:])
        ]
        self.mass_names = [f"{p}_mass_kg" for p in ("active", "derelict", "debris")]
        self.initial_counts, self.initial_masses = inventory(state)
        self.budgets = {
            name: (np.zeros_like(self.initial_counts), np.zeros(3))
            for name in ("sourcesink", "fragmentation", "atmosphere")
        }
        self.previous_cumulative = {}
        for name in self.budgets:
            self.observe(name)
        # Include the initial condition without pretending it covers an interval.
        self.last_time = state.time
        self.pending = np.zeros(len(state.active_counts), dtype=np.int64)
        self._write_snapshot(state, 0.0, self.pending)

    def observe(self, name):
        original = getattr(self.simulation, name).step

        def observed(state):
            counts, masses = inventory(state)
            result = original(state)
            after_counts, after_masses = inventory(state)
            self.budgets[name][0][:] += after_counts - counts
            self.budgets[name][1][:] += after_masses - masses
            return result

        getattr(self.simulation, name).step = observed

    def _write_snapshot(self, state, dt, collisions):
        super()._write_snapshot(state, dt, collisions)
        counts, masses = inventory(state)
        expected_counts = self.initial_counts + sum(b[0] for b in self.budgets.values())
        expected_masses = self.initial_masses + sum(b[1] for b in self.budgets.values())
        np.testing.assert_array_equal(counts, expected_counts)
        np.testing.assert_allclose(masses, expected_masses, rtol=1e-10, atol=1e-4)
        assert np.all(counts >= 0)
        assert np.all(np.isfinite(masses)) and np.all(masses >= -1e-8)
        row = {
            "time_s": float(state.time),
            "year": float(state.time / YEAR),
            "dt_s": float(dt),
            "years_since_launch_stop": float(state.time / YEAR - self.growth_years),
            "collision_events": int(collisions.sum()),
            **dict(zip(self.count_names, map(int, counts))),
            **dict(zip(self.mass_names, map(float, masses))),
        }
        for threshold in (0.001, 0.01, 0.1):
            bins = state.length_edges_m[:-1] >= threshold
            row[f"debris_ge_{threshold:g}_m"] = int(counts[2:][bins].sum())

        cumulative = {}
        for name, (delta_counts, delta_masses) in self.budgets.items():
            cumulative.update(
                (f"{name}_delta_{key}", int(value))
                for key, value in zip(self.count_names, delta_counts)
            )
            cumulative.update(
                (f"{name}_delta_{key}", float(value))
                for key, value in zip(self.mass_names, delta_masses)
            )
        totals = self.simulation.fragmentation.totals or {}
        cumulative.update((key, totals.get(key, 0)) for key in COUNTERS)
        types = totals.get("events_by_type", {})
        for pair in PAIRS:
            for index, kind in enumerate(("catastrophic", "noncatastrophic")):
                cumulative[f"{kind}_{pair.replace('-', '_')}_events"] = types.get(
                    pair, [0, 0]
                )[index]
        cumulative["catastrophic_intact_events"] = sum(
            types.get(pair, [0, 0])[0] for pair in PAIRS if pair != "debris-debris"
        )
        for index, name in enumerate(self.count_names[2:]):
            cumulative[f"fragments_added_{name}"] = int(
                totals.get("fragments_per_length_bin", np.zeros(len(counts) - 2))[index]
            )
        row.update(
            (key, value - self.previous_cumulative.get(key, 0))
            for key, value in cumulative.items()
        )
        self.previous_cumulative = cumulative
        with self.budget_path.open("a", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=row)
            if not self.history:
                writer.writeheader()
            writer.writerow(row)
        self.history.append(row)


def config_values(config):
    return {
        key: value
        for key, value in vars(config).items()
        if not key.startswith("_")
        and not isinstance(value, ModuleType)
        and not callable(value)
    }


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, default=lambda v: v.tolist()) + "\n")


def write_config(path, base, **overrides):
    path.write_text(
        "# Inherit physical assumptions and citations from the existing configuration.\n"
        f"from {base} import *\n"
        + "".join(f"{key} = {value!r}\n" for key, value in overrides.items())
    )
    return str(path)


def endpoint_summary(recorder, end_year):
    rows = recorder.history
    final = next(row for row in rows if row["time_s"] == end_year * YEAR)
    cutoff = next(row for row in rows if row["time_s"] == recorder.growth_years * YEAR)
    start_year = max(recorder.growth_years, end_year - 50)
    start = next(row for row in rows if row["time_s"] == start_year * YEAR)
    window = [row for row in rows if start["time_s"] < row["time_s"] <= final["time_s"]]
    duration = end_year - start_year
    result = {
        "end_year": end_year,
        "nfl_years": end_year - recorder.growth_years,
        "active_count": final["active_count"],
        "derelict_count": final["derelict_count"],
        "mean_derelict_mass_kg": final["derelict_mass_kg"] / final["derelict_count"]
        if final["derelict_count"]
        else None,
        "late_window_years": duration,
        "late_catastrophic_intact_events": sum(
            row["catastrophic_intact_events"] for row in window
        ),
        "late_collision_events": sum(row["collision_events"] for row in window),
        "skipped_events": sum(
            row["skipped_events"] for row in rows if row["time_s"] <= final["time_s"]
        ),
    }
    for threshold in (0.001, 0.01, 0.1):
        key = f"debris_ge_{threshold:g}_m"
        result[key] = final[key]
        result[f"{key}_nfl_growth_factor"] = (
            final[key] / cutoff[key] if cutoff[key] else None
        )
        result[f"{key}_late_change_per_year"] = (
            (final[key] - start[key]) / duration if duration else None
        )
        bins = [
            name
            for name, lower in zip(
                recorder.count_names[2:], recorder.simulation.state.length_edges_m[:-1]
            )
            if lower >= threshold
        ]
        for process in ("fragmentation", "atmosphere"):
            result[f"{key}_late_{process}_net_change"] = sum(
                row[f"{process}_delta_{name}"] for row in window for name in bins
            )
    return result


def run_case(
    directory,
    scenario,
    growth_years,
    nfl_years,
    pmd,
    seed,
    variant="baseline",
    numerics=None,
    endpoints=None,
):
    """Run one independent realization, keeping compliance after the swap."""
    start = perf_counter()
    numerics = numerics or {}
    endpoints = sorted(endpoints or [growth_years + nfl_years])
    directory.mkdir()
    growth_config = write_config(
        directory / "growth_config.py",
        f"tools.sourcesink.config.{scenario}_config",
        pmd_compliance_fraction=pmd,
    )
    nfl_config = write_config(
        directory / "nfl_config.py",
        "tools.sourcesink.config.none_config",
        pmd_compliance_fraction=pmd,
    )
    recorder_config = write_config(
        directory / "recorder_config.py",
        "tools.acceleration.recorder_config",
        output_path=str(directory / "simulation.csv"),
    )
    core = write_config(
        directory / "core_config.py",
        "tools.core.config.opt_config",
        **{key: value for key, value in numerics.items() if key == "dt_max"},
    )
    collision = write_config(
        directory / "collision_config.py",
        "tools.acceleration.collision_config",
        **{key: value for key, value in numerics.items() if key == "leap_epsilon"},
    )
    fragmentation = write_config(
        directory / "fragmentation_config.py",
        "tools.acceleration.fragmentation_config",
        **{
            key: value for key, value in numerics.items() if key.startswith("response_")
        },
    )
    sim = controller(
        core,
        seed=seed,
        overload_recorder_config_path=recorder_config,
        overload_collision_config_path=collision,
        overload_fragmentation_config_path=fragmentation,
        overload_sourcesink_config_path=growth_config,
    )
    recorder = ExperimentRecorder(sim.recorder.config, sim, directory, growth_years)
    sim.recorder = sim.state.recorderModule = recorder
    paths = list((PROJECT_ROOT / "src/tools").rglob("*.py"))
    paths += list((PROJECT_ROOT / "data/raw").rglob("*.csv"))
    paths += list(Path(__file__).parent.glob("*.py"))
    metadata = {
        "scenario": scenario,
        "growth_years": growth_years,
        "nfl_years": nfl_years,
        "pmd": pmd,
        "seed": seed,
        "variant": variant,
        "numerical_overrides": numerics,
        "status": "running",
        "core_config": config_values(sim.config),
        "growth_config": config_values(sim.sourcesink.config),
        "collision_config": config_values(sim.collision.config),
        "fragmentation_config": config_values(sim.fragmentation.config),
        "atmosphere_config": config_values(sim.atmosphere.config),
        "recorder_config": config_values(sim.recorder.config),
        "sha256": {
            str(p.relative_to(PROJECT_ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths
        },
    }
    write_json(directory / "metadata.json", metadata)
    print(f"\nRunning {directory.name}", flush=True)
    sim.run_debug(growth_years * YEAR)
    del sim.sourcesink.step
    sim.module_swap(overload_launch_config_path=nfl_config)
    recorder.observe("sourcesink")
    assert sim.sourcesink.pmd_compliance_fraction == pmd
    metadata["nfl_config"] = config_values(sim.sourcesink.config)
    write_json(directory / "metadata.json", metadata)
    # Flush exact endpoint and late-window baselines with the existing run API.
    # These explicit integration boundaries are shared by all numerical variants.
    stops = sorted(set(endpoints + [max(growth_years, end - 50) for end in endpoints]))
    for end in stops:
        if end > growth_years:
            sim.run_debug(end * YEAR)
    elapsed = perf_counter() - start
    summaries = [
        {
            "scenario": scenario,
            "growth_years": growth_years,
            "pmd": pmd,
            "seed": seed,
            "variant": variant,
            "wall_s": elapsed,
            **endpoint_summary(recorder, end),
        }
        for end in endpoints
    ]
    write_json(directory / "summary.json", summaries)
    metadata.update(status="complete", wall_s=elapsed)
    write_json(directory / "metadata.json", metadata)
    for name in recorder.budgets:
        delattr(getattr(sim, name), "step")
    executor = getattr(sim.fragmentation, "_executor", None)
    if executor is not None:
        executor.shutdown()
    recorder.simulation = None
    print(json.dumps(summaries), flush=True)
    return summaries


def arguments(
    description, growth=(30, 50), nfl=100, pmd=(0.9, 0.95, 0.99), seeds=range(42, 52)
):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--output", type=Path)
    if growth is not None:
        parser.add_argument(
            "--growth-years", type=float, nargs="+", default=list(growth)
        )
    if nfl is not None:
        parser.add_argument("--nfl-years", type=float, default=nfl)
    parser.add_argument("--pmd", type=float, nargs="+", default=list(pmd))
    parser.add_argument("--seeds", type=int, nargs="+", default=list(seeds))
    parser.add_argument(
        "--dry-run", action="store_true", help="Print cases without running them"
    )
    return parser


def run_suite(name, args, cases):
    if args.dry_run:
        print(
            json.dumps(
                {"suite": name, "run_count": len(cases), "cases": cases}, indent=2
            )
        )
        return
    directory = (
        args.output or PROJECT_ROOT / "results/experiments" / f"{name}_{time_ns()}"
    ).resolve()
    directory.mkdir(parents=True)
    write_json(directory / "suite.json", {"suite": name, "cases": cases})
    print(f"Writing experiments to {directory}", flush=True)
    for case in cases:
        label = (
            f"{case['scenario']}_g{case['growth_years']:g}_pmd{case['pmd']:g}"
            f"_seed{case['seed']}_{case.get('variant', 'baseline')}"
        )
        results = run_case(directory / label, **case)
        summary_path = directory / "summary.csv"
        new = not summary_path.exists()
        with summary_path.open("a", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=results[0])
            if new:
                writer.writeheader()
            writer.writerows(results)
    print(f"\nCompleted {len(cases)} runs: {directory / 'summary.csv'}", flush=True)
