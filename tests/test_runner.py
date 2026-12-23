import json

import numpy as np
import pandas as pd
import pytest

from tools.run import YEAR, run_simulation


def test_run_records_both_phases_and_reproduces_counts(tmp_path):
    results = []
    for name in ["first", "repeat"]:
        path = tmp_path / f"{name}.csv"
        meta = run_simulation(
            path,
            launch_years=0.002,
            no_launch_years=0.002,
            record_interval=0,
            timestep=15625,
            seed=42,
        )
        frame = pd.read_csv(path)
        assert meta["status"] == "complete"
        assert meta["end_time_s"] == 0.004 * YEAR
        assert frame.time_s.max() == meta["end_time_s"]
        assert (0.002 * YEAR) in frame.time_s.unique()
        assert meta["maximum_actual_step_s"] == 15625
        assert len(meta["maximum_collisions_per_step_by_shell"]) == 36
        assert json.loads(path.with_suffix(".metadata.json").read_text()) == meta
        initial = frame[frame.time_s == 0]
        assert initial.debris_count.sum() == 52016044
        assert initial.active_count.sum() == 16541
        assert initial.derelict_count.sum() == 1697
        maxima = frame[frame.dt_s.gt(0)].groupby("shell_index").collision_events.max()
        np.testing.assert_array_equal(
            maxima, meta["maximum_collisions_per_step_by_shell"]
        )
        results.append(frame)
    pd.testing.assert_frame_equal(*results)


def test_invalid_settings_do_not_create_output(tmp_path):
    path = tmp_path / "invalid.csv"
    for settings in [
        dict(timestep=1),
        dict(pmd=2),
        dict(launch_years=-1),
        dict(collision_limit=0),
        dict(record_interval=float("nan")),
    ]:
        with pytest.raises(ValueError):
            run_simulation(path, **settings)
        assert not path.exists()
    path.write_text("existing result")
    with pytest.raises(FileExistsError):
        run_simulation(path)
    assert path.read_text() == "existing result"
