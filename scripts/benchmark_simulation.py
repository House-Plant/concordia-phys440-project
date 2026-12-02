"""Reproducible timing, full-state checkpoints and invariant checks.

Run with the project's Python. Outputs go to results/benchmarks, never simulation.csv.
Checkpoints are local pickle files: load only files you created yourself.
"""

import argparse
import copy
import json
import pickle
from collections import Counter
from importlib import import_module
from pathlib import Path
from tempfile import NamedTemporaryFile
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


def build(seed=42, config_path="src/tools/core/config/opt_config.py"):
    from tools.acceleration import recorder

    with (
        patch("tools.recorder.recorder.RecorderModule", NullRecorder),
        patch.object(recorder, "RecorderModule", NullRecorder),
    ):
        return controller(config_path, seed=seed)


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
    with NamedTemporaryFile(dir=Path(path).parent, suffix=".pkl", delete=False) as file:
        temporary = Path(file.name)
        pickle.dump(copy.deepcopy(sim, memo), file)
    temporary.replace(path)


def summary(sim):
    s = sim.state
    result = {"year": s.time / YEAR, "dt": s.dt}
    result["bulk_collisions"] = int(getattr(sim.collision, "bulk_events", 0))
    result["bulk_breakups"] = int(
        (getattr(sim.fragmentation, "totals", None) or {}).get("bulk_breakups", 0)
    )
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
    p.add_argument("--config", default="src/tools/core/config/opt_config.py")
    p.add_argument("--resume", type=Path)
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--max-wall", type=float, default=float("inf"))
    p.add_argument("--steps", type=int, default=2**63 - 1)
    p.add_argument("--reference", action="store_true")
    p.add_argument("--accelerated", action="store_true")
    p.add_argument("--collision-target", type=int)
    p.add_argument("--workers", type=int)
    p.add_argument("--reuse-survivors", action="store_true", default=None)
    p.add_argument("--hybrid", action="store_true", default=None)
    p.add_argument("--dt-max", type=float)
    p.add_argument("--response-samples", type=int)
    p.add_argument("--response-resolution", type=int)
    p.add_argument("--bulk-mass-limit", type=float)
    p.add_argument("--bulk-minimum", type=int)
    p.add_argument("--collision-minimum", type=int)
    p.add_argument("--record", type=Path)
    p.add_argument("--check-every-step", action="store_true")
    args = p.parse_args()
    if args.resume:
        with args.resume.open("rb") as file:
            sim = pickle.load(file)
    else:
        sim = build(args.seed, args.config)
    if args.reference:
        from tools.core.config import default_config as reference

        # Select the implementations actually used by the current default,
        # including size-grouped collision sampling and shared physical inputs.
        def default_class(key, name):
            config = controller._load_module(reference.default_module_paths[key])
            return getattr(import_module(config.module_name), name)

        CollisionModule = default_class("ccp", "CollisionModule")
        FragmentationModule = default_class("fgp", "FragmentationModule")
        AtmosphereModule = default_class("acp", "AtmosphereModule")

        sim.collision = sim.state.collisionModule = CollisionModule(
            sim.collision.config
        )
        sim.fragmentation = sim.state.fragmentationModule = FragmentationModule(
            sim.fragmentation.config
        )
        sim.atmosphere = sim.state.atmospherModule = AtmosphereModule(
            sim.atmosphere.config
        )
        if args.collision_target is None:
            args.collision_target = reference.n
        if args.dt_max is None:
            args.dt_max = reference.dt_max
        sim.config.collision_window_seconds = reference.collision_window_seconds
        sim.collision_window_seconds = reference.collision_window_seconds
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
    if args.workers is not None:
        sim.fragmentation.config.parallel_shells = args.workers
    if args.reuse_survivors is not None:
        sim.collision.config.reuse_surviving_targets = args.reuse_survivors
    if args.dt_max is not None:
        sim.config.dt_max = args.dt_max
    if args.hybrid is not None:
        for module in (sim.collision, sim.fragmentation):
            module.config.hybrid = args.hybrid
    for argument, attribute in [
        (args.response_samples, "response_samples"),
        (args.response_resolution, "response_resolution"),
        (args.bulk_mass_limit, "bulk_mass_limit_kg"),
    ]:
        if argument is not None:
            setattr(sim.fragmentation.config, attribute, argument)
    if args.bulk_minimum is not None:
        sim.fragmentation.config.bulk_minimum = args.bulk_minimum
    if args.collision_minimum is not None:
        sim.collision.config.bulk_minimum = args.collision_minimum
    if args.record:
        from tools.acceleration.recorder import RecorderModule

        sim.recorder = sim.state.recorderModule = RecorderModule(
            SimpleNamespace(output_path=args.record, record_interval_seconds=YEAR / 12)
        )
    start = last = perf_counter()
    total = Counter()
    steps = collisions = 0
    while sim.state.time < args.years * YEAR and steps < args.steps:
        if perf_counter() - start >= args.max_wall:
            break
        total.update(sim.step_debug(time_remaining=args.years * YEAR - sim.state.time))
        steps += 1
        collisions += sum(sim.state.collisions_this_step.values())
        if args.check_every_step:
            summary(sim)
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
    if hasattr(sim.recorder, "finish"):
        sim.recorder.finish(sim.state)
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
