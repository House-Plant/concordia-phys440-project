"""Recording cadence must bound output without losing interval event totals."""

import csv
from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_fragmentation import make_state
from tools.acceleration.recorder import RecorderModule as FastRecorder
from tools.core.controller import controller
from tools.recorder.config.default_config import record_interval_seconds
from tools.recorder.recorder import RecorderModule


@pytest.fixture(params=[RecorderModule, FastRecorder])
def recorder_class(request):
    return request.param


def read_rows(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def advance(recorder, state, dt, counts=(0, 0, 0)):
    state.dt = dt
    state.time += dt
    state.collisions_this_step = {
        (("active", shell, 0, 0), ("derelict", shell, 0, 0)): count
        for shell, count in enumerate(counts)
        if count
    }
    recorder.step(state)


def test_variable_steps_accumulate_events_and_save_endpoint(tmp_path, recorder_class):
    path = tmp_path / "snapshots.csv"
    recorder = recorder_class(
        SimpleNamespace(output_path=path, record_interval_seconds=100.0)
    )
    state = make_state()
    # A nonzero start must use elapsed recording time, not absolute simulation time.
    state.time = 1000.0
    advance(recorder, state, 30.0, (1, 2, 0))
    advance(recorder, state, 30.0, (0, 3, 0))
    assert path.read_text() == ""
    state.active_counts[1, 0] += 7
    advance(recorder, state, 45.0, (4, 0, 0))
    rows = read_rows(path)
    assert len(rows) == 3
    assert {float(row["time_s"]) for row in rows} == {1105.0}
    assert {float(row["dt_s"]) for row in rows} == {105.0}
    assert [int(row["collision_events"]) for row in rows] == [5, 5, 0]
    assert int(rows[1]["active_count"]) == 47
    assert state.dt == 45.0
    np.testing.assert_array_equal(state.active_counts[1], [17, 10, 10, 10])

    advance(recorder, state, 10.0, (0, 0, 9))
    assert len(read_rows(path)) == 3
    recorder.finish(state)
    recorder.finish(state)
    rows = read_rows(path)
    assert len(rows) == 6
    assert {float(row["dt_s"]) for row in rows[-3:]} == {10.0}
    assert sum(int(row["collision_events"]) for row in rows) == 19
    # Continuing after a flush must start a fresh interval and event tally.
    advance(recorder, state, 100.0)
    assert all(int(row["collision_events"]) == 0 for row in read_rows(path)[-3:])


def test_safe_default_skips_expensive_histograms(tmp_path, recorder_class, monkeypatch):
    path = tmp_path / "snapshots.csv"
    recorder = recorder_class(SimpleNamespace(output_path=path))
    state = make_state()

    def unexpected_histogram(*args):
        pytest.fail("Skipped steps must not build population histograms")

    monkeypatch.setattr(state, "get_satellite_age_counts", unexpected_histogram)
    monkeypatch.setattr(state, "get_debris_counts", unexpected_histogram)
    recorder.finish(state)  # Finishing an empty run does not write a snapshot.
    for _ in range(1000):
        advance(recorder, state, record_interval_seconds / 10000)
    assert path.read_text() == ""


def test_long_physics_step_records_once_without_interpolation(tmp_path, recorder_class):
    path = tmp_path / "snapshots.csv"
    recorder = recorder_class(
        SimpleNamespace(output_path=path, record_interval_seconds=100.0)
    )
    state = make_state()
    advance(recorder, state, 350.0, (0, 8, 0))
    recorder.finish(state)
    rows = read_rows(path)
    assert len(rows) == 3
    assert {float(row["time_s"]) for row in rows} == {350.0}
    assert {float(row["dt_s"]) for row in rows} == {350.0}
    assert sum(int(row["collision_events"]) for row in rows) == 8


@pytest.mark.parametrize("interval", [0.0, 30.0])
def test_zero_opt_out_and_exact_boundary(tmp_path, recorder_class, interval):
    path = tmp_path / "snapshots.csv"
    recorder = recorder_class(
        SimpleNamespace(output_path=path, record_interval_seconds=interval)
    )
    state = make_state()
    for _ in range(3):
        advance(recorder, state, 30.0, (0, 1, 0))
    recorder.finish(state)
    rows = read_rows(path)
    assert len(rows) == 9
    assert sum(int(row["collision_events"]) for row in rows) == 3


@pytest.mark.parametrize("interval", [-1.0, float("inf"), float("nan")])
def test_invalid_interval_preserves_existing_output(tmp_path, recorder_class, interval):
    path = tmp_path / "snapshots.csv"
    path.write_text("existing output\n")
    with pytest.raises(ValueError, match="record_interval_seconds"):
        recorder_class(
            SimpleNamespace(output_path=path, record_interval_seconds=interval)
        )
    assert path.read_text() == "existing output\n"


@pytest.mark.parametrize("run_method", ["run", "run_debug"])
def test_controller_flushes_short_final_interval(tmp_path, monkeypatch, run_method):
    state = make_state()
    state.recorderModule = RecorderModule(
        SimpleNamespace(output_path=tmp_path / "snapshots.csv")
    )
    noop = SimpleNamespace(step=lambda state: None)
    state.sourcesinkModule = state.collisionModule = noop
    state.fragmentationModule = state.atmospherModule = noop

    def build_state(self, *args, **kwargs):
        self.config = SimpleNamespace(n=10, alpha=0.5, collision_window_seconds=1000.0)
        return state

    monkeypatch.setattr(controller, "_build_state", build_state)
    monkeypatch.setattr(controller, "_dt_calculate", lambda self: 30.0)
    simulation = controller()
    getattr(simulation, run_method)(75.0)
    rows = read_rows(state.recorderModule.output_path)
    assert len(rows) == 3
    assert {float(row["time_s"]) for row in rows} == {75.0}
    assert {float(row["dt_s"]) for row in rows} == {75.0}


def test_classified_events_survive_skipped_snapshots(tmp_path, recorder_class):
    recorder = recorder_class(
        SimpleNamespace(
            output_path=tmp_path / "events.csv", record_interval_seconds=100
        )
    )
    state = make_state()
    state.fragmentationModule = SimpleNamespace(last_step=None)
    for step in range(4):
        state.fragmentationModule.last_step = {
            "time": state.time,
            "dt": 30.0,
            "collision_events_by_shell": np.array([[1, 0], [0, 2], [0, 0]]),
            "fragments_per_shell": np.array([100, 20, 0]),
            "catastrophic_active_events_per_shell": np.array([1, 0, 0]),
        }
        advance(recorder, state, 30.0, (1, 2, 0))
    recorder.finish(state)
    rows = read_rows(recorder.output_path)
    assert len(rows) == 3
    assert [int(r["catastrophic_collision_events"]) for r in rows] == [4, 0, 0]
    assert [int(r["noncatastrophic_collision_events"]) for r in rows] == [0, 8, 0]
    assert [int(r["fragments_created"]) for r in rows] == [400, 80, 0]
    assert [int(r["catastrophic_active_collision_events"]) for r in rows] == [4, 0, 0]
    advance(recorder, state, 30.0)  # Stale diagnostics must not be counted again.
    recorder.finish(state)
    assert all(
        r["catastrophic_collision_events"] == ""
        for r in read_rows(recorder.output_path)[-3:]
    )


def test_missing_classification_is_unknown_not_zero(tmp_path, recorder_class):
    recorder = recorder_class(
        SimpleNamespace(output_path=tmp_path / "events.csv", record_interval_seconds=0)
    )
    state = make_state()
    advance(recorder, state, 30.0, (0, 4, 0))
    rows = read_rows(recorder.output_path)
    assert rows[1]["collision_events"] == "4"
    assert all(
        row[column] == ""
        for row in rows
        for column in (
            "catastrophic_collision_events",
            "noncatastrophic_collision_events",
            "fragments_created",
        )
    )
