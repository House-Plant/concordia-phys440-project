"""Replay compaction must conserve events and retain observed populations."""

import json
from pathlib import Path

import pandas as pd
import pytest

from tools.visualization.orbital_observatory import (
    EVENT_COLUMNS,
    YEAR,
    load_replay,
    rank_cases,
    verify_replay,
)


def make_case(path):
    path.mkdir()
    metadata = {
        "status": "complete",
        "growth_years": 3,
        "seed": 42,
        "pmd": 0.9,
        "core_config": {"shell_edges_m": [200000, 250000], "earth_radius_m": 6371000},
    }
    (path / "metadata.json").write_text(json.dumps(metadata))
    rows = []
    for year in range(7):
        rows.append(
            {
                "time_s": year * YEAR,
                "dt_s": YEAR if year else 0,
                "shell_index": 0,
                "active_count": 10 - year,
                "derelict_count": 1,
                "debris_under_0.01_m": 10 + year,
                "debris_under_0.1_m": 20 + year,
                "debris_count": 30 + year,
                "catastrophic_collision_events": 2 if year else 0,
                "noncatastrophic_collision_events": 3 if year else 0,
                "fragments_created": 20 if year else 0,
                "collision_events": 5 if year else 0,
                "catastrophic_active_collision_events": 1 if 0 < year <= 3 else 0,
            }
        )
    pd.DataFrame(rows).to_csv(path / "simulation.csv", index=False)
    return path


def test_grouping_preserves_cutoff_endpoints_and_every_event(tmp_path):
    case = make_case(tmp_path / "case")
    payload = load_replay(case, group_size=4)
    assert [frame["y"] for frame in payload["frames"]] == [0, 3, 6]
    assert payload["frames"][1]["v"] == [[7, 1, 13, 10, 10]]
    assert payload["frames"][-1]["v"] == [[4, 1, 16, 10, 10]]
    for index, name in enumerate(EVENT_COLUMNS, start=1):
        recorded = sum(row[index] for event in payload["events"] for row in event["s"])
        assert recorded == payload["totals"][name]
    assert payload["totals"]["catastrophic_collision_events"] == 12
    assert payload["totals"]["catastrophic_active_collision_events"] == 3
    assert payload["events"][-1]["s"][0][5] == 0
    assert payload["events"][1]["a"] == 0
    assert payload["events"][1]["b"] == 3


def test_unknown_active_classifications_are_not_silently_zero(tmp_path):
    case = make_case(tmp_path / "case")
    data = pd.read_csv(case / "simulation.csv")
    data.loc[2, "catastrophic_active_collision_events"] = float("nan")
    data.to_csv(case / "simulation.csv", index=False)
    with pytest.raises(ValueError, match="Missing event classifications"):
        load_replay(case)


def test_replay_must_match_original_trajectory(tmp_path):
    a, b = make_case(tmp_path / "original"), make_case(tmp_path / "replay")
    assert verify_replay(a, b)["rows"] == 7
    data = pd.read_csv(b / "simulation.csv")
    data.loc[4, "active_count"] += 1
    data.to_csv(b / "simulation.csv", index=False)
    with pytest.raises(ValueError, match="differs"):
        verify_replay(a, b)


def test_selection_uses_time_normalized_increase_and_completed_mainline_cases(tmp_path):
    suite = tmp_path / "growth_mainline"
    suite.mkdir()
    for name, early, late, status, growth in [
        ("dramatic", 10, 1000, "complete", 50),
        ("less", 100, 200, "complete", 50),
        ("running", 1, 100000, "running", 50),
        ("smoke", 1, 100000, "complete", 0.02),
    ]:
        case = suite / name
        case.mkdir()
        (case / "metadata.json").write_text(
            json.dumps({"status": status, "growth_years": growth})
        )
        pd.DataFrame(
            {
                "year": [0, 5, 10, 140, 145, 150],
                "dt_s": [0, 5 * YEAR, 5 * YEAR, 130 * YEAR, 5 * YEAR, 5 * YEAR],
                "collision_events": [0, early, early, late, late, late],
            }
        ).to_csv(case / "environment.csv", index=False)
    ranked = rank_cases(tmp_path)
    assert [Path(row["case"]).name for row in ranked] == ["dramatic", "less"]
    assert ranked[0]["late_rate"] == 200
    assert ranked[0]["early_rate"] == 2
