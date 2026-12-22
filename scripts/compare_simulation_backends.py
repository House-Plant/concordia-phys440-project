"""Matched late-state, warmed individual-event timing (no bulk approximation)."""

import argparse
import json
import pickle
from importlib import import_module
from statistics import median
from time import perf_counter

from benchmark_simulation import NullRecorder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint")
    parser.add_argument("--steps", type=int, default=500)
    parser.add_argument("--dt", type=float, default=1.0)
    args = parser.parse_args()
    with open(args.checkpoint, "rb") as file:
        data = file.read()
    results = {}
    for backend in ("reference", "compiled_exact"):
        if backend == "reference":
            from tools.reference.config import core_config as default_config
            from tools.core.controller import controller

            def default_class(key, name):
                config = controller._load_module(
                    default_config.default_module_paths[key]
                )
                return getattr(import_module(config.module_name), name)

            CollisionModule = default_class("ccp", "CollisionModule")
            FragmentationModule = default_class("fgp", "FragmentationModule")
            AtmosphereModule = default_class("acp", "AtmosphereModule")
        else:
            from tools.atmosphere.atmosphere import AtmosphereModule
            from tools.collision.full import CollisionModule
            from tools.fragmentation.full import FragmentationModule
        trials = []
        for _ in range(3):
            sim = pickle.loads(data)
            for attr, field, cls in [
                ("collision", "collisionModule", CollisionModule),
                ("fragmentation", "fragmentationModule", FragmentationModule),
                ("atmosphere", "atmospherModule", AtmosphereModule),
            ]:
                config = getattr(sim, attr).config
                config.hybrid = False
                config.reuse_surviving_targets = False
                config.parallel_shells = 0
                instance = cls(config)
                setattr(sim, attr, instance)
                setattr(sim.state, field, instance)
            sim.recorder = sim.state.recorderModule = NullRecorder()
            sim._dt_calculate = lambda: args.dt
            sim.step_debug()  # Warm imports, lookup tables and JIT outside timing.
            begin = perf_counter()
            collisions = 0
            for _ in range(args.steps):
                sim.step_debug()
                collisions += sum(sim.state.collisions_this_step.values())
            trials.append({"seconds": perf_counter() - begin, "collisions": collisions})
        results[backend] = {
            "trials": trials,
            "median_seconds": median(row["seconds"] for row in trials),
        }
        print(json.dumps({backend: results[backend]}), flush=True)
    results["speedup"] = (
        results["reference"]["median_seconds"]
        / results["compiled_exact"]["median_seconds"]
    )
    results.update(steps=args.steps, dt=args.dt)
    print(json.dumps(results), flush=True)


if __name__ == "__main__":
    main()
