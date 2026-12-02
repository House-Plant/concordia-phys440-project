"""Compare exact event processing and bulk numerics from the SAME late state."""

import argparse
import json
import pickle
from time import perf_counter

import numpy as np
from benchmark_simulation import NullRecorder, summary
from scipy.stats import gamma

from tools.acceleration.atmosphere import AtmosphereModule
from tools.acceleration.collision import CollisionModule
from tools.acceleration.fragmentation import FragmentationModule
from tools.core.randomness import RandomStreams


def load_trial(data):
    sim = pickle.loads(data)
    # Recorded checkpoints retain their CSV path; validation must never
    # append trial trajectories to the source simulation's output.
    sim.recorder = sim.state.recorderModule = NullRecorder()
    return sim


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint")
    parser.add_argument("--years", type=float, default=0.1)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--dt-max", type=float, default=62500.0)
    parser.add_argument("--response-resolution", type=int, default=64)
    parser.add_argument("--response-samples", type=int, default=32768)
    parser.add_argument("--bulk-mass-limit", type=float, default=10.0)
    parser.add_argument("--bulk-minimum", type=int, default=128)
    parser.add_argument("--collision-minimum", type=int, default=32)
    parser.add_argument("--collision-target", type=int, default=10**12)
    args = parser.parse_args()
    with open(args.checkpoint, "rb") as file:
        data = file.read()
    for hybrid in (False, True):
        samples = []
        begin = perf_counter()
        for seed in range(args.seeds):
            sim = load_trial(data)
            for attr, field, cls in [
                ("collision", "collisionModule", CollisionModule),
                ("fragmentation", "fragmentationModule", FragmentationModule),
                ("atmosphere", "atmospherModule", AtmosphereModule),
            ]:
                instance = cls(getattr(sim, attr).config)
                setattr(sim, attr, instance)
                setattr(sim.state, field, instance)
            sim.config.n = args.collision_target
            sim.config.dt_max = args.dt_max
            sim.mu_limit = gamma.ppf(sim.config.alpha, a=args.collision_target + 1)
            sim.collision.config.reuse_surviving_targets = True
            sim.collision.config.hybrid = hybrid
            sim.fragmentation.config.hybrid = hybrid
            sim.fragmentation.config.parallel_shells = 1
            sim.fragmentation.config.response_resolution = args.response_resolution
            sim.fragmentation.config.response_samples = args.response_samples
            sim.fragmentation.config.bulk_mass_limit_kg = args.bulk_mass_limit
            sim.fragmentation.config.bulk_minimum = args.bulk_minimum
            sim.collision.config.bulk_minimum = args.collision_minimum
            sim.state.random_streams = RandomStreams(9000 + seed)
            start = sim.state.time
            before = sim.state.debris_counts.sum(axis=(0, 2))
            if not samples and not hybrid:
                print(
                    json.dumps(
                        {
                            "initial_year": start / 31557600,
                            "initial_debris_by_length": before.tolist(),
                            "dt_max": args.dt_max,
                            "collision_target": args.collision_target,
                            "bulk_mass_limit_kg": args.bulk_mass_limit,
                        }
                    ),
                    flush=True,
                )
            events = 0
            while sim.state.time < start + args.years * 31557600:
                sim.step(time_remaining=start + args.years * 31557600 - sim.state.time)
                events += sum(sim.state.collisions_this_step.values())
            summary(sim)
            values = [
                *map(int, sim.state.debris_counts.sum(axis=(0, 2)) - before),
                events,
                int(sim.state.active_counts.sum()),
                float(sim.state.debris_total_mass_kg.sum()),
            ]
            samples.append(values)
            print(
                json.dumps({"hybrid": hybrid, "seed": seed, "values": values}),
                flush=True,
            )
        samples = np.asarray(samples)
        print(
            json.dumps(
                {
                    "hybrid": hybrid,
                    "wall_s": perf_counter() - begin,
                    "mean": samples.mean(0).tolist(),
                    "sem": (samples.std(0, ddof=1) / np.sqrt(len(samples))).tolist(),
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
