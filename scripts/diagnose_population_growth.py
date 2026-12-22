"""Isolated diagnostic controls; production physics/configuration is not edited."""

import argparse
import json
from time import perf_counter, time_ns
from unittest.mock import patch

import numpy as np

from tools.core.controller import PROJECT_ROOT, controller

YEAR = 365.25 * 86400


class NullRecorder:
    def __init__(self, config):
        pass

    def step(self, state):
        pass


def total_mass(state):
    return sum(
        getattr(state, name + "_total_mass_kg").sum()
        for name in ("active", "derelict", "debris")
    )


def build(output, seed):
    fragmentation = output / "fragmentation_config.py"
    fragmentation.write_text(
        "from tools.reference.config.fragmentation_config import *\n"
        "print_summary_at_exit = False\n"
    )
    with patch("tools.recorder.recorder.RecorderModule", NullRecorder):
        return controller(
            "src/tools/reference/config/core_config.py",
            seed=seed, overload_fragmentation_config_path=str(fragmentation)
        )


def run_control(name, output, years, seconds, seed):
    simulation = build(output, seed)
    state = simulation.state
    if name == "lethal_1cm":
        simulation.fragmentation.disable_min_projectile_length = 0.01
    if name == "drag_10x":
        state.atmospheric_density_kg_m3 = state.atmospheric_density_kg_m3 * 10
    if name == "no_debris_debris":
        simulation.collision.config.debris_debris = False
    if name == "avoidance":
        original = simulation.collision.get_collision_channels

        def channels(state, entities, shell):
            pairs, coefficients = original(state, entities, shell)
            for index, (i, j) in enumerate(pairs):
                first, second = entities[i], entities[j]
                types = (first[0], second[0])
                if types == ("active", "active"):
                    coefficients[index] = 0
                elif "active" in types:
                    other = second if first[0] == "active" else first
                    if other[0] == "derelict" or (
                        other[0] == "debris" and state.length_edges_m[other[2]] >= 0.1
                    ):
                        coefficients[index] *= 0.01
            return pairs, coefficients

        simulation.collision.get_collision_channels = channels
    initial_mass = total_mass(state)
    source_net_mass = atmosphere_mass_lost = fragmentation_mass_delta = 0.0
    atmosphere_debris_removed = fragmentation_debris_net = 0
    steps = 0
    started = perf_counter()
    while state.time < years * YEAR and perf_counter() - started < seconds:
        state.dt = min(simulation._dt_calculate(), years * YEAR - state.time)
        before = total_mass(state)
        simulation.sourcesink.step(state)
        source_net_mass += total_mass(state) - before
        simulation.collision.step(state)
        before = total_mass(state)
        debris_before = int(state.debris_counts.sum())
        simulation.fragmentation.step(state)
        fragmentation_mass_delta += total_mass(state) - before
        fragmentation_debris_net += int(state.debris_counts.sum()) - debris_before
        before = total_mass(state)
        debris_before = int(state.debris_counts.sum())
        simulation.atmosphere.step(state)
        atmosphere_mass_lost += before - total_mass(state)
        atmosphere_debris_removed += debris_before - int(state.debris_counts.sum())
        state.time += state.dt
        steps += 1
    result = dict(
        control=name,
        seed=seed,
        year=state.time / YEAR,
        wall_s=perf_counter() - started,
        steps=steps,
        initial_mass_kg=initial_mass,
        final_mass_kg=total_mass(state),
        source_net_mass_kg=source_net_mass,
        atmosphere_mass_lost_kg=atmosphere_mass_lost,
        fragmentation_mass_delta_kg=fragmentation_mass_delta,
        fragmentation_debris_net=fragmentation_debris_net,
        atmosphere_debris_removed=atmosphere_debris_removed,
        active=int(state.active_counts.sum()),
        derelict=int(state.derelict_counts.sum()),
        debris=int(state.debris_counts.sum()),
        debris_by_length=state.debris_counts.sum(axis=(0, 2)),
        debris_by_shell=state.debris_counts.sum(axis=(1, 2)),
        debris_by_area_mass=state.debris_counts.sum(axis=(0, 1)),
        fragmentation=simulation.fragmentation.totals,
    )
    (output / f"{name}.json").write_text(
        json.dumps(result, indent=2, default=lambda v: v.tolist())
    )
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if not k.startswith("debris_by") and k != "fragmentation"
            }
        ),
        flush=True,
    )
    print("event types", result["fragmentation"]["events_by_type"], flush=True)
    return result


def controlled_cratering(output, seed):
    simulation = build(output, seed)
    state = simulation.state
    state.active_counts[:] = 0
    state.derelict_counts[:] = 0
    state.debris_counts[:] = 0
    state.active_total_mass_kg[:] = 0
    state.derelict_total_mass_kg[:] = 0
    state.debris_total_mass_kg[:] = 0
    target, projectile = ("derelict", 18, 0, 0), ("debris", 18, 0, 2)
    state.add_entities([(target, 1000)], random_generator=state.rng("source_sink"))
    state.add_entities([(projectile, 1000)])
    state.collisions_this_step[(target, projectile)] = 1000
    before = total_mass(state)
    simulation.fragmentation.step(state)
    result = dict(
        seed=seed,
        collisions=1000,
        projectile_mass_kg=state.debris_mass_kg[0, 2],
        state_mass_created_kg=total_mass(state) - before,
        recorded_crater_mass_kg=simulation.fragmentation.last_step[
            "satellite_crater_mass_kg"
        ],
        fragments_created=simulation.fragmentation.last_step["fragments_added"],
    )
    (output / "controlled_cratering.json").write_text(json.dumps(result, indent=2))
    print("controlled cratering", result, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", type=float, default=20)
    parser.add_argument("--seconds", type=float, default=25)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--controls",
        nargs="+",
        default=["baseline", "lethal_1cm", "avoidance", "drag_10x", "no_debris_debris"],
    )
    args = parser.parse_args()
    output = PROJECT_ROOT / "results/environment_inputs" / f"diagnosis_{time_ns()}"
    output.mkdir(parents=True)
    print("Output:", output, flush=True)
    controlled_cratering(output, args.seed)
    for name in args.controls:
        run_control(name, output, args.years, args.seconds, args.seed)


if __name__ == "__main__":
    main()
