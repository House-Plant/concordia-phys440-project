"""Reproducible timing, full-state checkpoints and invariant checks.

Run with the project's Python. Outputs go to results/benchmarks, never simulation.csv.
Checkpoints are local pickle files: load only files you created yourself.
"""

import argparse
import copy
import json
import pickle
from collections import Counter
from pathlib import Path
from time import perf_counter
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import numpy as np

from tools.core.controller import controller

YEAR = 365.25 * 86400


class NullRecorder:
    def __init__(self, *args):
        pass

    def step(self, state):
        pass


def build(seed=42):
    from tools.acceleration import recorder

    with (
        patch("tools.recorder.recorder.RecorderModule", NullRecorder),
        patch.object(recorder, "RecorderModule", NullRecorder),
    ):
        return controller("src/tools/core/config/opt_config.py", seed=seed)


def checkpoint(sim, path):
    modules = [sim.config, sim.initializer]
    modules += [
        getattr(m, "config", None)
        for m in (sim.collision, sim.fragmentation, sim.atmosphere, sim.sourcesink)
    ]
    memo = {}
    for module in modules:
        if isinstance(module, ModuleType):
            memo[id(module)] = SimpleNamespace(
                **{
                    k: v
                    for k, v in vars(module).items()
                    if not k.startswith("__") and not isinstance(v, ModuleType)
                }
            )
    with Path(path).open("wb") as file:
        pickle.dump(copy.deepcopy(sim, memo), file)


def summary(sim):
    s = sim.state
    result = {"year": s.time / YEAR, "dt": s.dt}
    for population in ("active", "derelict", "debris"):
        counts = getattr(s, population + "_counts")
        mass = getattr(s, population + "_total_mass_kg")
        assert np.all(counts >= 0)
        assert np.all(np.isfinite(mass)) and np.all(mass >= -1e-8)
        assert np.all(np.abs(mass[counts == 0]) < 1e-7)
        result[population] = int(counts.sum())
        result[population + "_mass_kg"] = float(mass.sum())
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--years", type=float, default=50)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--resume", type=Path)
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--max-wall", type=float, default=float("inf"))
    p.add_argument("--steps", type=int, default=2**63 - 1)
    p.add_argument("--reference", action="store_true")
    p.add_argument("--accelerated", action="store_true")
    p.add_argument("--collision-target", type=int)
    p.add_argument("--workers", type=int, default=0)
    p.add_argument("--reuse-survivors", action="store_true")
    args = p.parse_args()
    if args.resume:
        with args.resume.open("rb") as file:
            sim = pickle.load(file)
    else:
        sim = build(args.seed)
    if args.reference:
        from tools.atmosphere.atmosphere import AtmosphereModule
        from tools.test_tools.collision_opt import CollisionModule
        from tools.test_tools.fragmentation_opt_3 import FragmentationModule

        sim.collision = sim.state.collisionModule = CollisionModule(
            sim.collision.config
        )
        sim.fragmentation = sim.state.fragmentationModule = FragmentationModule(
            sim.fragmentation.config
        )
        sim.atmosphere = sim.state.atmospherModule = AtmosphereModule(
            sim.atmosphere.config
        )
    if args.accelerated:
        from tools.acceleration.atmosphere import AtmosphereModule
        from tools.acceleration.collision import CollisionModule
        from tools.acceleration.fragmentation import FragmentationModule

        sim.collision = sim.state.collisionModule = CollisionModule(
            sim.collision.config
        )
        sim.fragmentation = sim.state.fragmentationModule = FragmentationModule(
            sim.fragmentation.config
        )
        sim.atmosphere = sim.state.atmospherModule = AtmosphereModule(
            sim.atmosphere.config
        )
    if args.collision_target is not None:
        from scipy.stats import gamma

        sim.config.n = args.collision_target
        sim.mu_limit = gamma.ppf(sim.config.alpha, a=args.collision_target + 1)
    sim.fragmentation.config.parallel_shells = args.workers
    sim.collision.config.reuse_surviving_targets = args.reuse_survivors
    start = last = perf_counter()
    total = Counter()
    steps = collisions = 0
    while sim.state.time < args.years * YEAR and steps < args.steps:
        if perf_counter() - start >= args.max_wall:
            break
        total.update(sim.step_debug(time_remaining=args.years * YEAR - sim.state.time))
        steps += 1
        collisions += sum(sim.state.collisions_this_step.values())
        if perf_counter() - last >= 10:
            print(
                json.dumps(
                    {
                        "wall_s": perf_counter() - start,
                        "steps": steps,
                        "collisions": collisions,
                        **summary(sim),
                    }
                ),
                flush=True,
            )
            if args.checkpoint:
                args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
                checkpoint(sim, args.checkpoint)
            last = perf_counter()
    print(
        json.dumps(
            {
                "wall_s": perf_counter() - start,
                "steps": steps,
                "collisions": collisions,
                "modules_s": dict(total),
                **summary(sim),
            }
        ),
        flush=True,
    )
    if args.checkpoint:
        args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
        checkpoint(sim, args.checkpoint)


if __name__ == "__main__":
    main()
