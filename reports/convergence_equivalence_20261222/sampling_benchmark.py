"""Warm collision-only cost at one fixed dense state; no physical evolution."""

import csv
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from common import write_config

from tools.core.controller import PROJECT_ROOT, controller
from tools.core.randomness import RandomStreams

HERE = Path(__file__).resolve().parent
OUT = PROJECT_ROOT / "results/convergence_equivalence_20261222/benchmark"
CHECKPOINT = (
    PROJECT_ROOT
    / "results/final_analysis_20261221/cases/growth_baseline_g50_p0.9_s42/state_year_150.npz"
)


class NullRecorder:
    def __init__(self, *args):
        pass

    def step(self, state):
        pass


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with np.load(CHECKPOINT) as archive:
        checkpoint = {name: archive[name].copy() for name in archive.files}
    rows = []
    for mode in ["individual", "tau"]:
        config = write_config(
            OUT / f"{mode}_config.py", f"tools.core.config.{mode}_config"
        )
        with patch("tools.recorder.recorder.RecorderModule", NullRecorder):
            sim = controller(config, seed=30000)
        state = sim.state
        for name, value in checkpoint.items():
            setattr(state, name, float(value) if name == "time" else value.copy())
        state.dt = 62500.0
        # Warm compilation and static geometry caches on unchanged populations.
        sim.collision.step(state)
        for batch in range(5):
            cpu = wall = 0.0
            scheduled = 0
            before_bulk = int(getattr(sim.collision, "bulk_events", 0))
            for i in range(100):
                state.random_streams = RandomStreams(30000 + 100 * batch + i)
                start_wall = time.perf_counter()
                start_cpu = time.process_time()
                sim.collision.step(state)
                cpu += time.process_time() - start_cpu
                wall += time.perf_counter() - start_wall
                scheduled += sum(state.collisions_this_step.values())
            leaped = int(getattr(sim.collision, "bulk_events", 0)) - before_bulk
            rows.append(
                dict(
                    mode=mode,
                    batch=batch,
                    independent_collision_stages=100,
                    cap_s=62500,
                    epsilon=0.005,
                    checkpoint_year=150,
                    cpu_seconds=cpu,
                    wall_seconds=wall,
                    scheduled_collisions=scheduled,
                    leaped_collisions=leaped,
                    leaped_fraction=leaped / scheduled,
                )
            )
        for name in [
            "active_counts",
            "derelict_counts",
            "debris_counts",
            "active_total_mass_kg",
            "derelict_total_mass_kg",
            "debris_total_mass_kg",
        ]:
            np.testing.assert_array_equal(getattr(state, name), checkpoint[name])
    with (HERE / "data/collision_sampling_benchmark.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(
        "Matched fixed-state collision-only CPU/wall timings saved; no physical state was advanced."
    )


if __name__ == "__main__":
    main()
