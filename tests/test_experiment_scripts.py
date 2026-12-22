"""Research runs must preserve physics, isolate output and retain NFL compliance."""

import csv
import importlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = PROJECT_ROOT / "scripts/experiments"


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    return importlib.import_module("common")


def read_rows(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def test_observation_preserves_trajectory_rng_and_existing_output(
    tmp_path, monkeypatch, runner
):
    from tools.recorder.config import full_config as recorder_config

    sentinel = tmp_path / "existing.csv"
    sentinel.write_text("existing research output\n")
    monkeypatch.setattr(recorder_config, "output_path", str(sentinel))
    captured = []
    controller = runner.controller

    def capture(*args, **kwargs):
        sim = controller(*args, **kwargs)
        captured.append(sim)
        return sim

    monkeypatch.setattr(runner, "controller", capture)
    case = tmp_path / "instrumented"
    runner.run_case(case, "linear", 0.02, 0.04, 0.95, 43)
    observed = captured[0]
    metadata = json.loads((case / "metadata.json").read_text())
    assert metadata["status"] == "complete"
    assert metadata["growth_config"]["pmd_compliance_fraction"] == 0.95
    assert metadata["nfl_config"]["pmd_compliance_fraction"] == 0.95
    assert metadata["nfl_config"]["launch_scenario"] == "none"
    assert sentinel.read_text() == "existing research output\n"

    comparison_recorder = runner.write_config(
        tmp_path / "comparison_recorder.py",
        "tools.recorder.config.full_config",
        output_path=str(tmp_path / "comparison.csv"),
    )
    plain = controller(
        str(case / "core_config.py"),
        seed=43,
        overload_sourcesink_config_path=str(case / "growth_config.py"),
        overload_collision_config_path=str(case / "collision_config.py"),
        overload_fragmentation_config_path=str(case / "fragmentation_config.py"),
        overload_recorder_config_path=comparison_recorder,
    )
    plain.run(0.02 * runner.YEAR)
    plain.module_swap(overload_launch_config_path=str(case / "nfl_config.py"))
    plain.run(0.06 * runner.YEAR)
    for population in ("active", "derelict", "debris"):
        for suffix in ("counts", "total_mass_kg"):
            key = f"{population}_{suffix}"
            np.testing.assert_array_equal(
                getattr(observed.state, key), getattr(plain.state, key)
            )
    for group in ("_streams", "_shell_streams"):
        a = getattr(observed.state.random_streams, group)
        b = getattr(plain.state.random_streams, group)
        assert a.keys() == b.keys()
        for key in a:
            assert a[key].bit_generator.state == b[key].bit_generator.state

    environment = read_rows(case / "environment.csv")
    shell = read_rows(case / "simulation.csv")
    assert float(environment[0]["time_s"]) == 0
    assert float(environment[-1]["year"]) == 0.06
    assert sum(int(row["collision_events"]) for row in environment) == sum(
        int(row["collision_events"]) for row in shell
    )
    for previous, row in zip(environment, environment[1:]):
        for name in ("active_count", "derelict_count", "debris_0.001_to_0.01_m_count"):
            assert int(row[name]) - int(previous[name]) == sum(
                int(row[f"{process}_delta_{name}"])
                for process in ("sourcesink", "fragmentation", "atmosphere")
            )
    last_shells = [row for row in shell if float(row["time_s"]) == plain.state.time]
    assert len(last_shells) == len(plain.state.active_counts)
    for population in ("active", "derelict", "debris"):
        np.testing.assert_allclose(
            float(environment[-1][f"{population}_mass_kg"]),
            sum(float(row[f"{population}_total_mass_kg"]) for row in last_shells),
        )


def test_control_records_multiple_exact_endpoints_with_same_compliance(
    tmp_path, runner
):
    case = tmp_path / "control"
    summaries = runner.run_case(case, "none", 0, 0.04, 0.99, 43, endpoints=[0.02, 0.04])
    assert [row["end_year"] for row in summaries] == [0.02, 0.04]
    rows = read_rows(case / "environment.csv")
    assert {0, 0.02, 0.04}.issubset({float(row["year"]) for row in rows})
    assert all(int(row["sourcesink_delta_active_count"]) <= 0 for row in rows)
    for summary in summaries:
        key = "debris_ge_0.001_m"
        np.testing.assert_allclose(
            summary[f"{key}_late_change_per_year"] * summary["late_window_years"],
            summary[f"{key}_late_fragmentation_net_change"]
            + summary[f"{key}_late_atmosphere_net_change"],
        )


@pytest.mark.parametrize(
    "script,count",
    [("growth", 60), ("no_launch", 30), ("numerics", 18), ("launch_models", 180)],
)
def test_default_experiment_matrices(script, count):
    result = subprocess.run(
        [sys.executable, str(EXPERIMENTS / f"test_{script}.py"), "--dry-run"],
        check=True,
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
    )
    manifest = json.loads(result.stdout)
    assert manifest["run_count"] == len(manifest["cases"]) == count
