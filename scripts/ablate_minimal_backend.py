"""Matched-state ablation of the minimal collision/fragmentation backends.

Run from repo root with the locked environment. Synthetic scaled snapshots are
stress tests, not predictions. Pass --checkpoint to use a trusted actual late
state, or --growth-years to generate a physical 90% PMD linear-launch snapshot.
No original results or configs are modified.
"""

import argparse
import copy
import json
import pickle
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

from benchmark_simulation import YEAR, build, summary
from tools.collision.collision import CollisionModule
from tools.fragmentation.fragmentation import FragmentationModule
from tools.core.randomness import RandomStreams
from tools.reference.config import collision_config_opt, fragmentation_config_opt
from tools.reference.collision_opt_2 import CollisionModule as OriginalCollision
from tools.reference.fragmentation_opt_3 import FragmentationModule as OriginalFragmentation

from types import SimpleNamespace

FIELDS = {
    "collision": "collisionModule", "fragmentation": "fragmentationModule",
    "atmosphere": "atmospherModule", "sourcesink": "sourcesinkModule",
    "recorder": "recorderModule",
}
VARIANTS = (
    "production", "production_serial", "production_no_tau", "production_no_bulk",
    "original", "compiled_collision", "compiled_both", "tau_only",
    "minimal", "minimal_cdf", "compiled_reuse", "minimal_scalar",
    "minimal_scalar_cdf", "minimal_scalar_no_tau", "minimal_cached",
    "minimal_adaptive", "minimal_cached_no_tau",
)


def detached(state):
    # Avoid copying compiled response caches, threads and module configs.
    memo = {id(getattr(state, field)): None for field in FIELDS.values()}
    return copy.deepcopy(state, memo)


def set_module(sim, name, module):
    setattr(sim, name, module)
    setattr(sim.state, FIELDS[name], module)


def settings(module, **overrides):
    values = {k: v for k, v in vars(module).items() if not k.startswith("_")}
    values.update(overrides)
    return SimpleNamespace(**values)


def configure(sim, variant):
    # No change to geometry, launches/PMD, drag or outer timestep. Original
    # reservation is an explicit separate policy, not a timing-equivalent change.
    if variant.startswith("production"):
        if variant == "production_serial":
            sim.fragmentation.config.parallel_shells = 0
        elif variant == "production_no_tau":
            sim.collision.config.hybrid = False
        elif variant == "production_no_bulk":
            sim.fragmentation.config.hybrid = False
        return
    if variant == "original":
        c = OriginalCollision(settings(collision_config_opt))
        f = OriginalFragmentation(settings(fragmentation_config_opt))
    else:
        tau = variant in (
            "tau_only", "minimal", "minimal_cdf", "minimal_scalar",
            "minimal_scalar_cdf", "minimal_cached", "minimal_adaptive",
        )
        bulk = variant.startswith("minimal")
        scalar = variant.startswith(("minimal_scalar", "minimal_cached", "minimal_adaptive"))
        cached = variant.startswith(("minimal_cached", "minimal_adaptive"))
        c = CollisionModule(settings(
            sim.collision.config, sampling="hybrid" if tau else "compiled",
            reuse_surviving_targets=tau or bulk or variant == "compiled_reuse",
            adaptive_hybrid=variant == "minimal_adaptive",
        ))
        if variant == "compiled_collision":
            f = OriginalFragmentation(settings(fragmentation_config_opt))
        else:
            f = FragmentationModule(settings(
                sim.fragmentation.config, sampling="bulk" if bulk else "compiled",
                cdf_tables=variant.endswith("_cdf") or cached, parallel_shells=0,
                scalar_bookkeeping=scalar, cached_pairs=cached,
            ))
    set_module(sim, "collision", c)
    set_module(sim, "fragmentation", f)


def attach(sim, snapshot, seed):
    sim.state = detached(snapshot)
    sim.state.random_streams = RandomStreams(seed)
    for name, field in FIELDS.items():
        setattr(sim.state, field, getattr(sim, name))
    # The existing fast backend caches a typed list of shell RNGs. Rebind it
    # after resetting to the matched snapshot and fresh independent seed.
    if hasattr(sim.fragmentation, "_shell_rngs"):
        del sim.fragmentation._shell_rngs


def shutdown(sim):
    executor = getattr(sim.fragmentation, "_executor", None)
    if executor is not None:
        executor.shutdown()


def trial(snapshot, variant, seed, steps, dt, max_wall):
    sim = build(seed)
    sim.module_swap(overload_sourcesink_config_path="src/tools/sourcesink/config/none_config.py")
    configure(sim, variant)
    sim._dt_calculate = lambda: dt
    try:
        attach(sim, snapshot, seed)
        start = perf_counter()
        # Warm on a disposable copy of exactly the benchmark starting state.
        sim.step_debug()
        warm_seconds = perf_counter() - start
        attach(sim, snapshot, seed)
        sim.collision.bulk_events = 0
        sim.fragmentation.totals = None
        total = Counter()
        events = 0
        start = perf_counter()
        done = 0
        for _ in range(steps):
            total.update(sim.step_debug())
            events += sum(sim.state.collisions_this_step.values())
            done += 1
            if perf_counter() - start >= max_wall:
                break
        elapsed = perf_counter() - start
        return dict(variant=variant, seed=seed, steps=done,
                    seconds=elapsed, warm_seconds=warm_seconds, collisions=events,
                    modules_seconds=dict(total), **summary(sim),
                    debris_by_length=sim.state.debris_counts.sum(axis=(0, 2)).tolist(),
                    skipped_events=int(sim.fragmentation.totals["skipped_events"]),
                    fragments_created=int(sim.fragmentation.totals["fragments_added"]),
                    catastrophic_events=int(sim.fragmentation.totals["catastrophic_events"]))
    finally:
        shutdown(sim)


def full_trial(variant, seed, growth_years, nfl_years):
    """End-to-end scenario, retaining controller dt, exact launch cutoff and PMD."""
    sim = build(seed)
    configure(sim, variant)
    sim.module_swap(overload_sourcesink_config_path="src/tools/sourcesink/config/linear_config.py")
    try:
        initial = detached(sim.state)
        begin = perf_counter()
        sim.step_debug()
        warm_seconds = perf_counter() - begin
        attach(sim, initial, seed)
        sim.collision_history.clear()
        sim.collision_counts_in_window[:] = 0
        sim.last_recorded_time = sim.state.time
        sim.collision.bulk_events = 0
        sim.fragmentation.totals = None
        phases = []
        total = Counter()
        start = perf_counter()
        for name, end in (("growth", growth_years), ("no_launch", growth_years + nfl_years)):
            if name == "no_launch":
                sim.module_swap(overload_sourcesink_config_path="src/tools/sourcesink/config/none_config.py")
            phase_start = perf_counter()
            count = events = 0
            while sim.state.time < end * YEAR:
                total.update(sim.step_debug(time_remaining=end * YEAR - sim.state.time))
                count += 1
                events += sum(sim.state.collisions_this_step.values())
            row = dict(phase=name, seconds=perf_counter() - phase_start,
                       steps=count, collisions=events, **summary(sim),
                       debris_by_length=sim.state.debris_counts.sum(axis=(0, 2)).tolist())
            phases.append(row)
            print(json.dumps(row), flush=True)
        return dict(variant=variant, seed=seed, seconds=perf_counter() - start,
                    warm_seconds=warm_seconds, phases=phases,
                    modules_seconds=dict(total))
    finally:
        shutdown(sim)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--full-run", action="store_true")
    parser.add_argument("--growth-years", type=float, default=0.0)
    parser.add_argument("--nfl-years", type=float, default=0.0)
    parser.add_argument("--scale", type=int, default=1,
                        help="Synthetic multiplier for initial debris; not a physical scenario")
    parser.add_argument("--steps", type=int, default=100)
    parser.add_argument("--dt", type=float, default=62500.0)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=list(VARIANTS))
    parser.add_argument("--max-wall", type=float, default=60.0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.steps <= 0 or args.dt <= 0 or args.scale <= 0:
        parser.error("steps, dt and scale must be positive")
    if args.checkpoint and (args.growth_years or args.nfl_years):
        parser.error("choose checkpoint or generated growth state")
    if args.output.exists():
        parser.error("output already exists; choose a new path")
    if args.full_run:
        if args.checkpoint or args.scale != 1 or args.growth_years <= 0 or args.nfl_years <= 0:
            parser.error("full run requires positive growth/nfl years and unscaled initial state")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        results = dict(growth_years=args.growth_years, nfl_years=args.nfl_years, trials=[])
        for variant in args.variants:
            for seed in args.seeds:
                print(f"Full run {variant} seed {seed}", flush=True)
                row = full_trial(variant, seed, args.growth_years, args.nfl_years)
                results["trials"].append(row)
                args.output.write_text(json.dumps(results, indent=2))
                print(json.dumps(row), flush=True)
        timings = {v: median(r["seconds"] for r in results["trials"] if r["variant"] == v)
                   for v in args.variants}
        results["relative_throughput"] = {v: timings["production"] / t for v, t in timings.items()} if "production" in timings else {}
        args.output.write_text(json.dumps(results, indent=2))
        print(json.dumps(results["relative_throughput"]), flush=True)
        return
    if args.checkpoint:
        with args.checkpoint.open("rb") as file:
            snapshot = detached(pickle.load(file).state)
    else:
        sim = build(42)
        try:
            if args.growth_years:
                sim.module_swap(overload_sourcesink_config_path="src/tools/sourcesink/config/linear_config.py")
                sim.run(args.growth_years * YEAR)
            if args.nfl_years:
                sim.module_swap(overload_sourcesink_config_path="src/tools/sourcesink/config/none_config.py")
                sim.run((args.growth_years + args.nfl_years) * YEAR)
            snapshot = detached(sim.state)
        finally:
            shutdown(sim)
    snapshot.debris_counts *= args.scale
    snapshot.debris_total_mass_kg *= args.scale
    args.output.parent.mkdir(parents=True, exist_ok=True)
    data = dict(
        growth_years=args.growth_years, nfl_years=args.nfl_years,
        snapshot_year=snapshot.time / YEAR,
        scale=args.scale, dt=args.dt, requested_steps=args.steps,
        initial_debris=int(snapshot.debris_counts.sum()), trials=[],
    )
    for variant in args.variants:
        for seed in args.seeds:
            print(f"Starting {variant} seed {seed}", flush=True)
            row = trial(snapshot, variant, seed, args.steps, args.dt, args.max_wall)
            data["trials"].append(row)
            args.output.write_text(json.dumps(data, indent=2))
            print(json.dumps(row), flush=True)
    timings = {
        variant: median(r["seconds"] for r in data["trials"]
                        if r["variant"] == variant and r["steps"] == args.steps)
        for variant in args.variants
        if all(r["steps"] == args.steps for r in data["trials"] if r["variant"] == variant)
    }
    data["median_seconds"] = timings
    if "production" in timings:
        data["relative_throughput"] = {k: timings["production"] / v for k, v in timings.items()}
    args.output.write_text(json.dumps(data, indent=2))
    print(json.dumps(data.get("relative_throughput", timings)), flush=True)


if __name__ == "__main__":
    main()
