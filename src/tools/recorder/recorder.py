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

        # The first state supplies the histogram boundaries for the CSV header.
        self.output_path.write_text("", encoding="utf-8")
        self.header_written = False

    def step(self, state: SimulationState) -> None:
        active_ages = state.get_satellite_age_counts("active")
        derelict_ages = state.get_satellite_age_counts("derelict")
        active = active_ages.sum(axis=1)
        derelict = derelict_ages.sum(axis=1)
        debris_by_length = state.get_debris_counts().sum(axis=2)
        debris = debris_by_length.sum(axis=1)
        debris_under = debris_by_length.cumsum(axis=1)
        dt = state.dt
        time = state.time

        collisions = [0] * len(active)
        for (first, second), count in state.get_collisions_this_step().items():
            collisions[first[1]] += count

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
