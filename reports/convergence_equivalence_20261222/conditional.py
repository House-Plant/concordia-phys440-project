"""Matched-checkpoint individual/tau convergence experiments; source unchanged.

Execute through reports/final_analysis_20261221/launch.py (the existing import
shim). Checkpoints contain arrays only and are loaded without pickle.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from common import config_values, write_config, write_json

from tools.core.controller import PROJECT_ROOT, controller
from tools.core.randomness import RandomStreams

OUT = PROJECT_ROOT / "results/convergence_equivalence_20261222"
YEAR = 31557600.0
CHECKPOINT_ROOT = (
    PROJECT_ROOT / "results/final_analysis_20261221/cases/growth_baseline_g50_p0.9_s42"
)


class NullRecorder:
    def __init__(self, *args):
        pass

    def step(self, state):
        pass


def run(case):
    directory = OUT / "conditional" / case["id"]
    directory.mkdir(parents=True, exist_ok=False)
    path = CHECKPOINT_ROOT / f"state_year_{case['checkpoint_year']}.npz"
    with np.load(path) as archive:
        checkpoint = {name: archive[name].copy() for name in archive.files}
    mode, cap = case["mode"], case["cap_s"]
    core = write_config(
        directory / "core_config.py", f"tools.core.config.{mode}_config", dt_max=cap
    )
    collision = write_config(
        directory / "collision_config.py",
        f"tools.collision.config.{mode}_config",
        leap_epsilon=case.get("epsilon", 0.005),
    )
    source = write_config(
        directory / "sourcesink_config.py",
        "tools.sourcesink.config.none_config",
        pmd_compliance_fraction=0.9,
    )
    records = []
    metadata = dict(
        case=case, status="running", checkpoint=str(path.relative_to(PROJECT_ROOT))
    )
    write_json(directory / "metadata.json", metadata)
    start_case = time.perf_counter()
    for seed in case["seeds"]:
        started = time.perf_counter()
        with patch("tools.recorder.recorder.RecorderModule", NullRecorder):
            sim = controller(
                core,
                seed=seed,
                overload_collision_config_path=collision,
                overload_sourcesink_config_path=source,
            )
        state = sim.state
        for name in [
            "shell_edges_m",
            "age_edges",
            "length_edges_m",
            "area_to_mass_edges_m2_per_kg",
            "relative_speed_m_s",
            "atmospheric_density_kg_m3",
        ]:
            np.testing.assert_array_equal(getattr(state, name), checkpoint[name])
        for name, value in checkpoint.items():
            setattr(state, name, float(value) if name == "time" else value.copy())
        state.random_streams = RandomStreams(seed)
        state.seed = seed
        state.collisions_this_step.clear()
        sim.last_recorded_time = state.time
        sim.collision_history.clear()
        sim.collision_counts_in_window[:] = 0
        assert sim.collision.config.reuse_surviving_targets
        assert (
            sim.fragmentation.config.sampling == "compiled"
            and not sim.fragmentation.config.hybrid
        )
        assert sim.fragmentation.config.parallel_shells == 0
        assert sim.collision.config.hybrid == (mode == "tau")
        initial = state.debris_counts.sum(axis=(0, 2))
        target = state.time + case["duration_s"]
        start_advance = time.perf_counter()
        steps = collisions = 0
        smallest_step, largest_step = float("inf"), 0.0
        next_report = start_advance + 20
        while state.time < target:
            sim.step(time_remaining=target - state.time)
            smallest_step = min(smallest_step, state.dt)
            largest_step = max(largest_step, state.dt)
            steps += 1
            collisions += sum(state.collisions_this_step.values())
            if time.perf_counter() > next_report:
                print(
                    json.dumps(
                        dict(
                            id=case["id"],
                            seed=seed,
                            elapsed_s=time.perf_counter() - start_advance,
                            advanced_years=(state.time - float(checkpoint["time"]))
                            / YEAR,
                        )
                    ),
                    flush=True,
                )
                next_report = time.perf_counter() + 20
            if time.perf_counter() - start_advance > case.get(
                "max_replicate_wall_s", 600
            ):
                metadata.update(
                    status="incomplete", reason="Explicit pilot budget reached"
                )
                write_json(directory / "metadata.json", metadata)
                raise TimeoutError(case["id"])
        final = state.debris_counts.sum(axis=(0, 2))
        totals = sim.fragmentation.totals
        row = dict(
            seed=seed,
            mode=mode,
            cap_s=cap,
            epsilon=case.get("epsilon", 0.005),
            checkpoint_year=case["checkpoint_year"],
            duration_s=case["duration_s"],
            steps=steps,
            setup_s=start_advance - started,
            advance_s=time.perf_counter() - start_advance,
            scheduled_collisions=int(collisions),
            leaped_collisions=int(getattr(sim.collision, "bulk_events", 0)),
            skipped_events=int(totals["skipped_events"]),
            bulk_breakups=int(totals["bulk_breakups"]),
            catastrophic_events=int(totals["catastrophic_events"]),
            catastrophic_intact_events=int(
                sum(
                    value[0]
                    for pair, value in totals.get("events_by_type", {}).items()
                    if pair != "debris-debris"
                )
            ),
            minimum_actual_step_s=smallest_step,
            maximum_actual_step_s=largest_step,
        )
        assert row["bulk_breakups"] == 0
        for threshold in [0.001, 0.01, 0.1]:
            select = state.length_edges_m[:-1] >= threshold
            row[f"debris_ge_{threshold:g}_m"] = int(final[select].sum())
            row[f"delta_debris_ge_{threshold:g}_m"] = int(
                (final - initial)[select].sum()
            )
        for population in ["active", "derelict", "debris"]:
            counts = getattr(state, population + "_counts")
            mass = getattr(state, population + "_total_mass_kg")
            assert (
                (counts >= 0).all()
                and np.isfinite(mass).all()
                and (mass >= -1e-8).all()
            )
        records.append(row)
        (directory / "records.json").write_text(json.dumps(records, indent=2) + "\n")
        print(json.dumps(dict(id=case["id"], **row)), flush=True)
        if len(records) == 1:
            metadata.update(
                core_config=config_values(sim.config),
                collision_config=config_values(sim.collision.config),
                fragmentation_config=config_values(sim.fragmentation.config),
                source_config=config_values(sim.sourcesink.config),
            )
    metadata.update(
        status="complete", n=len(records), wall_s=time.perf_counter() - start_case
    )
    write_json(directory / "metadata.json", metadata)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=Path, required=True)
    arguments = parser.parse_args()
    run(json.loads(arguments.case.read_text()))
