"""Run the simulation and write population records plus the numerical settings."""

import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from tools.core.config import default_config
from tools.core.controller import controller

YEAR = 365.25 * 86400


def configuration(directory, name, base, **settings):
    path = Path(directory) / f"{name}.py"
    path.write_text(
        f"from {base} import *\n"
        + "".join(f"{key} = {value!r}\n" for key, value in settings.items())
    )
    return str(path)


def run_simulation(
    output,
    *,
    launch_years=50.0,
    no_launch_years=100.0,
    pmd=0.9,
    seed=42,
    timestep=default_config.dt_max,
    collision_limit=default_config.n,
    launch_scenario="linear",
    record_interval=YEAR / 12,
):
    """Run two source phases, preserving state and random streams at the cutoff."""
    output = Path(output).resolve()
    metadata_path = output.with_suffix(".metadata.json")
    for value in (launch_years, no_launch_years, record_interval):
        if not math.isfinite(value) or value < 0:
            raise ValueError(
                "Durations and recording interval must be finite and nonnegative."
            )
    if launch_years + no_launch_years <= 0:
        raise ValueError("Total simulation duration must be positive.")
    if not math.isfinite(pmd) or not 0 <= pmd <= 1:
        raise ValueError("PMD compliance must be between zero and one.")
    if not math.isfinite(timestep) or timestep < default_config.dt_min:
        raise ValueError(f"Timestep cap must be at least {default_config.dt_min:g} s.")
    if collision_limit < 1 or int(collision_limit) != collision_limit:
        raise ValueError("Collision limit must be a positive integer.")
    if output.exists() or metadata_path.exists():
        raise FileExistsError(f"Choose an unused output path: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata = dict(
        status="running",
        seed=seed,
        reference_date=default_config.reference_date,
        launch_years=launch_years,
        no_launch_years=no_launch_years,
        launch_scenario=launch_scenario,
        pmd_compliance=pmd,
        timestep_cap_s=timestep,
        initial_timestep_s=min(default_config.dt, timestep),
        minimum_timestep_s=default_config.dt_min,
        collision_limit=collision_limit,
        alpha=default_config.alpha,
        collision_window_seconds=default_config.collision_window_seconds,
        record_interval_s=record_interval,
        steps=0,
    )
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n")
    try:
        with TemporaryDirectory(prefix="orbital-debris-") as temporary:
            core = configuration(
                temporary,
                "core",
                "tools.core.config.default_config",
                dt_max=timestep,
                dt=min(default_config.dt, timestep),
                n=collision_limit,
            )
            source = configuration(
                temporary,
                "source",
                "tools.sourcesink.config.default_config",
                launch_scenario=launch_scenario,
                pmd_compliance_fraction=pmd,
            )
            no_launch = configuration(
                temporary,
                "no_launch",
                "tools.sourcesink.config.none_config",
                pmd_compliance_fraction=pmd,
            )
            recorder = configuration(
                temporary,
                "recorder",
                "tools.recorder.config.default_config",
                output_path=str(output),
                record_interval_seconds=record_interval,
            )
            sim = controller(
                core,
                seed=seed,
                overload_sourcesink_config_path=source,
                overload_recorder_config_path=recorder,
            )
            sim.recorder._write_snapshot(
                sim.state, 0.0, np.zeros(len(sim.state.active_counts), dtype=np.int64)
            )
            smallest_step, largest_step = float("inf"), 0.0
            largest_shell_events = np.zeros(
                len(sim.state.active_counts), dtype=np.int64
            )
            for target in (launch_years, launch_years + no_launch_years):
                while sim.state.time < target * YEAR:
                    sim.step(time_remaining=target * YEAR - sim.state.time)
                    metadata["steps"] += 1
                    smallest_step = min(smallest_step, sim.state.dt)
                    largest_step = max(largest_step, sim.state.dt)
                    shell_events = np.zeros_like(largest_shell_events)
                    for (
                        first,
                        _second,
                    ), count in sim.state.collisions_this_step.items():
                        shell_events[first[1]] += count
                    np.maximum(
                        largest_shell_events, shell_events, out=largest_shell_events
                    )
                sim.recorder.finish(sim.state)
                if target == launch_years:
                    sim.module_swap(overload_sourcesink_config_path=no_launch)
            metadata.update(
                status="complete",
                end_time_s=sim.state.time,
                minimum_actual_step_s=smallest_step,
                maximum_actual_step_s=largest_step,
                maximum_collisions_per_step_by_shell=largest_shell_events.tolist(),
                active_count=int(sim.state.active_counts.sum()),
                derelict_count=int(sim.state.derelict_counts.sum()),
                debris_count=int(sim.state.debris_counts.sum()),
            )
    except Exception as error:
        metadata.update(status="failed", error=str(error))
        raise
    finally:
        metadata_path.write_text(json.dumps(metadata, indent=2) + "\n")
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch-years", type=float, default=50)
    parser.add_argument("--no-launch-years", type=float, default=100)
    parser.add_argument("--pmd", type=float, default=0.9)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--timestep",
        type=float,
        default=default_config.dt_max,
        help="Maximum adaptive timestep in seconds (default: 62500).",
    )
    parser.add_argument(
        "--collision-limit",
        type=int,
        default=default_config.n,
        help="Per-shell collision-count control n (default: 1000000000000).",
    )
    parser.add_argument(
        "--launch-scenario",
        choices=["none", "constant", "linear", "moderate", "high"],
        default="linear",
    )
    parser.add_argument(
        "--record-interval",
        type=float,
        default=YEAR / 12,
        help="Seconds between outputs; zero records every step.",
    )
    parser.add_argument("--output", type=Path, default=Path("results/simulation.csv"))
    args = vars(parser.parse_args())
    try:
        result = run_simulation(**args)
    except (ValueError, FileExistsError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
