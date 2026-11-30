"""Save population counts and collisions to CSV after each timestep."""

import csv
from pathlib import Path

from tools.core.state import SimulationState


class RecorderModule:
    """Append one row per altitude shell for each completed timestep."""

    def __init__(self, module_config):
        self.config = module_config
        self.output_path = Path(module_config.output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        # Start a fresh CSV for this run.
        with self.output_path.open("w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerow(
                [
                    "time_s",
                    "dt_s",
                    "shell_index",
                    "active_count",
                    "derelict_count",
                    "debris_count",
                    "collision_events",
                ]
            )

    def step(self, state: SimulationState) -> None:
        active = state.get_satellite_age_counts("active").sum(axis=1)
        derelict = state.get_satellite_age_counts("derelict").sum(axis=1)
        debris = state.get_debris_counts().sum(axis=(1, 2))
        dt = state.dt
        time = state.time

        collisions = [0] * len(active)
        for (first, second), count in state.get_collisions_this_step().items():
            collisions[first[1]] += count

        with self.output_path.open("a", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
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
                    ]
                )
