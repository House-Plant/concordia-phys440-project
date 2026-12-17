"""Build a compact, self-contained orbital replay from saved experiment CSVs.

Rendering and spatial sampling happen after the simulation. Interval aggregation
retains every event count; population values remain observed endpoints.
"""

import argparse
import json
import math
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pandas as pd

YEAR = 365.25 * 86400
ASSETS = {
    "d3-array.js": "https://cdn.jsdelivr.net/npm/d3-array@3.2.4/dist/d3-array.min.js",
    "d3-geo.js": "https://cdn.jsdelivr.net/npm/d3-geo@3.1.1/dist/d3-geo.min.js",
    "topojson-client.js": "https://cdn.jsdelivr.net/npm/topojson-client@3.1.0/dist/topojson-client.min.js",
    "land.json": "https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/land-110m.json",
}
EVENT_COLUMNS = [
    "catastrophic_collision_events",
    "noncatastrophic_collision_events",
    "fragments_created",
    "collision_events",
    "catastrophic_active_collision_events",
]
POPULATION_COLUMNS = [
    "active_count",
    "derelict_count",
    "debris_under_0.01_m",
    "debris_under_0.1_m",
    "debris_count",
]


def rank_cases(root):
    """Rank completed mainline growth cases by increase in annualized collision rate.

    Use all completed intervals ending in the first/last ten-year windows, with
    their actual total exposure. Exclude smoke runs and numerical variants.
    """
    rows = []
    for path in Path(root).glob("growth_*/**/metadata.json"):
        meta = json.loads(path.read_text())
        if (
            meta.get("status") != "complete"
            or meta.get("growth_years", 0) < 10
            or meta.get("variant", "baseline") != "baseline"
        ):
            continue
        data = pd.read_csv(
            path.parent / "environment.csv",
            usecols=["year", "dt_s", "collision_events"],
        )
        end = data.year.max()

        def rate(start, stop):
            window = data[(data.year > start) & (data.year <= stop)]
            exposure = window.dt_s.sum() / YEAR
            return float(window.collision_events.sum() / exposure) if exposure else 0.0

        early, late = rate(0, 10), rate(end - 10, end)
        rows.append(
            {
                "case": str(path.parent),
                "early_rate": early,
                "late_rate": late,
                "increase": late - early,
            }
        )
    return sorted(rows, key=lambda row: row["increase"], reverse=True)


def verify_replay(original, replay):
    """Require exact agreement of every original CSV field, including age bins/RNG outcomes."""
    original, replay = Path(original), Path(replay)
    header = list(pd.read_csv(original / "simulation.csv", nrows=0))
    a = pd.read_csv(original / "simulation.csv", chunksize=3600)
    b = pd.read_csv(replay / "simulation.csv", usecols=header, chunksize=3600)
    rows = 0
    from itertools import zip_longest

    for left, right in zip_longest(a, b):
        if left is None or right is None or not left.equals(right[header]):
            raise ValueError("Replay differs from the saved mainline trajectory")
        rows += len(left)
    return {"verified": True, "rows": rows, "columns": len(header)}


def load_replay(directory, group_size=1):
    """Aggregate adjacent intervals, preserving all counts and launch-cutoff endpoints."""
    directory = Path(directory)
    meta = json.loads((directory / "metadata.json").read_text())
    if meta.get("status") != "complete":
        raise ValueError("Replay must be a completed experiment")
    columns = ["time_s", "dt_s", "shell_index", *POPULATION_COLUMNS, *EVENT_COLUMNS]
    data = pd.read_csv(directory / "simulation.csv", usecols=columns).sort_values(
        ["time_s", "shell_index"]
    )
    # An initial state has zero exposure, so its missing interval diagnostics are zero.
    data.loc[data.dt_s == 0, EVENT_COLUMNS] = data.loc[
        data.dt_s == 0, EVENT_COLUMNS
    ].fillna(0)
    if data[EVENT_COLUMNS].isna().any().any():
        raise ValueError("Missing event classifications; use an event-aware replay")
    if (
        data.catastrophic_active_collision_events > data.catastrophic_collision_events
    ).any():
        raise ValueError(
            "Active catastrophic event count exceeds all catastrophic events"
        )
    core = meta["core_config"]
    edges = np.asarray(core["shell_edges_m"], dtype=float) / 1000
    ns = len(edges) - 1
    frames, events, pending = [], [], []
    boundaries = {0.0, float(meta["growth_years"]) * YEAR, float(data.time_s.max())}
    start = 0.0

    def emit():
        nonlocal start
        last = pending[-1]
        populations = last[POPULATION_COLUMNS].to_numpy(dtype=np.int64)
        populations[:, 4] -= populations[:, 3]
        populations[:, 3] -= populations[:, 2]
        if (populations < 0).any():
            raise ValueError("Debris cumulative bins are not monotone")
        totals = sum(item[EVENT_COLUMNS].to_numpy(dtype=np.int64) for item in pending)
        rows = [
            [shell, *map(int, values)]
            for shell, values in enumerate(totals)
            if values.any()
        ]
        end = float(last.time_s.iloc[0]) / YEAR
        frames.append({"y": round(end, 8), "v": populations.tolist()})
        events.append({"a": round(start, 8), "b": round(end, 8), "s": rows})
        start = end
        pending.clear()

    for t, group in data.groupby("time_s", sort=True):
        if len(group) != ns or not np.array_equal(
            group.shell_index.to_numpy(), np.arange(ns)
        ):
            raise ValueError("Every snapshot must contain each shell exactly once")
        if not pending:
            start = float(t - group.dt_s.iloc[0]) / YEAR
        pending.append(group)
        if len(pending) >= group_size or t in boundaries:
            emit()
    if pending:
        emit()
    return {
        "source": str(directory),
        "seed": meta["seed"],
        "pmd": meta["pmd"],
        "growthYears": meta["growth_years"],
        "shellEdgesKm": edges.tolist(),
        "earthRadiusKm": float(core["earth_radius_m"]) / 1000,
        "recordedSnapshots": int(data.time_s.nunique()),
        "groupSize": group_size,
        "frames": frames,
        "events": events,
        "totals": {name: int(data[name].sum()) for name in EVENT_COLUMNS},
    }


def render_case(case, output, telemetry=None, assets_cache=Path("results/observatory")):
    case, output = Path(case), Path(output)
    telemetry = Path(telemetry) if telemetry else case
    verification = (
        verify_replay(case, telemetry) if case != telemetry else {"verified": True}
    )
    cache = Path(assets_cache)
    cache.mkdir(parents=True, exist_ok=True)
    assets = {}
    for name, url in ASSETS.items():
        path = cache / name
        if not path.exists():
            with urlopen(url, timeout=30) as response:
                path.write_bytes(response.read())
        assets[name] = path.read_text()
    template = Path(__file__).with_suffix(".html").read_text()
    scene = Path(__file__).with_suffix(".js").read_text()
    libraries = "\n".join(
        "<script>\n" + assets[name] + "\n</script>"
        for name in ASSETS
        if name.endswith(".js")
    )
    shell = (
        template.replace("__LAND_DATA__", assets["land.json"])
        .replace("__BUNDLED_LIBRARIES__", libraries)
        .replace("__SCENE_CODE__", scene)
    )
    factor = 4
    while True:
        payload = load_replay(telemetry, group_size=factor)
        payload.update(originalSource=str(case), verification=verification)
        markup = shell.replace(
            "__POPULATION_DATA__", json.dumps(payload, separators=(",", ":"))
        )
        if len(markup.encode()) < 980_000:
            break
        factor += 1
        if factor > payload["recordedSnapshots"]:
            raise ValueError("Animation template exceeds the inline size budget")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(markup)
    output.with_suffix(".data.json").write_text(
        json.dumps(payload, separators=(",", ":"))
    )
    return {
        "output": str(output),
        "bytes": len(markup.encode()),
        "groups": len(payload["frames"]),
        "verification": verification,
        "totals": payload["totals"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path)
    parser.add_argument("--telemetry", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results/observatory/orbital-observatory-mainline.html"),
    )
    args = parser.parse_args()
    case = args.case
    if case is None:
        ranked = rank_cases(Path("results/experiments"))
        if not ranked:
            parser.error("No completed mainline growth experiments were found")
        case = Path(ranked[0]["case"])
    print(json.dumps(render_case(case, args.output, args.telemetry), indent=2))


if __name__ == "__main__":
    main()
