"""Save bounded-frequency population snapshots and accumulated collisions to CSV."""

import csv
from math import isfinite
from pathlib import Path

import numpy as np

from tools.core.state import SimulationState
from tools.recorder.config.default_config import record_interval_seconds


class RecorderModule:
    """Record completed states at least one configured simulated interval apart.

    Populations are endpoint snapshots; collision counts cover the entire recorded
    interval. ``finish`` also saves a shorter final interval without duplicating
    the last snapshot. Recording never changes the physics timestep.
    """

    def __init__(self, module_config):
        self.config = module_config
        self.interval = float(
            getattr(module_config, "record_interval_seconds", record_interval_seconds)
        )
        if not isfinite(self.interval) or self.interval < 0:
            raise ValueError("record_interval_seconds must be finite and nonnegative")
        self.last_time = None
        self.pending = None
        self.output_path = Path(module_config.output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        # The first state supplies the histogram boundaries for the CSV header.
        self.output_path.write_text("", encoding="utf-8")
        self.header_written = False

    def step(self, state: SimulationState) -> None:
        if self.last_time is None:
            self.last_time = state.time - state.dt
            self.pending = np.zeros(len(state.active_counts), dtype=np.int64)
        for (first, second), count in state.get_collisions_this_step().items():
            self.pending[first[1]] += count
        if state.time - self.last_time >= self.interval:
            self.finish(state)

    def finish(self, state: SimulationState) -> None:
        """Flush already-observed steps at run end; safe to call repeatedly."""
        if self.last_time is not None and state.time > self.last_time:
            self._write_snapshot(state, state.time - self.last_time, self.pending)
            self.last_time = state.time
            self.pending.fill(0)

    def _write_snapshot(self, state, dt, collisions) -> None:
        active_ages = state.get_satellite_age_counts("active")
        derelict_ages = state.get_satellite_age_counts("derelict")
        active = active_ages.sum(axis=1)
        derelict = derelict_ages.sum(axis=1)
        debris_by_length = state.get_debris_counts().sum(axis=2)
        debris = debris_by_length.sum(axis=1)
        debris_under = debris_by_length.cumsum(axis=1)
        time = state.time

        with self.output_path.open("a", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            if not self.header_written:
                writer.writerow(
                    [
                        "time_s",
                        "dt_s",
                        "shell_index",
                        "active_count",
                        "derelict_count",
                        "debris_count",
                        "collision_events",
                    ]
                    + [
                        f"debris_under_{upper:g}_m"
                        for upper in state.length_edges_m[1:]
                    ]
                    + [
                        f"{population}_age_{lower}_to_{upper}_s"
                        for population in ("active", "derelict")
                        for lower, upper in zip(
                            state.age_edges[:-1], state.age_edges[1:]
                        )
                    ]
                )
                self.header_written = True
            for shell in range(len(active)):
                writer.writerow(
                    [
                        time,
                        dt,
                        shell,
                        active[shell],
                        derelict[shell],
                        debris[shell],
                        collisions[shell],
                        *debris_under[shell],
                        *active_ages[shell],
                        *derelict_ages[shell],
                    ]
                )
