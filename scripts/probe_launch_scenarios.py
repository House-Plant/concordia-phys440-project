"""Time-box normal-physics runs toward 200 years, including CSV recording."""

import argparse
import json
from pathlib import Path
from time import perf_counter, time_ns

from tools.core.controller import PROJECT_ROOT, controller

YEAR = 365.25 * 86400
SCENARIOS = ("none", "constant", "linear", "moderate", "high")


def probe(scenario, output, wall_seconds, years, seed):
    folder = output / scenario
    folder.mkdir()
    recorder = folder / "recorder_config.py"
    recorder.write_text(
        'module_name = "tools.recorder.recorder"\n'
        f"output_path = {str(folder / 'simulation.csv')!r}\n"
    )
    source = folder / "sourcesink_config.py"
    source.write_text(
        "from tools.sourcesink.config.default_config import *\n"
        f"launch_scenario = {scenario!r}\n"
    )
    fragmentation = folder / "fragmentation_config.py"
    fragmentation.write_text(
        "from tools.reference.config.fragmentation_config import *\n"
        "print_summary_at_exit = False\n"
    )
    simulation = controller(
        "src/tools/reference/config/core_config.py",
        seed=seed,
        overload_recorder_config_path=str(recorder),
        overload_sourcesink_config_path=str(source),
        overload_fragmentation_config_path=str(fragmentation),
    )
    state = simulation.state
    samples = []
    steps = collisions = 0
    module_seconds = dict.fromkeys(
        ("sourcesink", "collision", "fragmentation", "atmosphere", "recorder"), 0.0
    )
    started = perf_counter()

    def snapshot():
        return dict(
            wall_s=perf_counter() - started,
            year=state.time / YEAR,
            dt_s=state.dt,
            steps=steps,
            collisions=collisions,
            active=int(state.active_counts.sum()),
            derelict=int(state.derelict_counts.sum()),
            debris=int(state.debris_counts.sum()),
            module_seconds=module_seconds.copy(),
        )

    samples.append(snapshot())
    while state.time < years * YEAR and perf_counter() - started < wall_seconds:
        timings = simulation.step_debug(time_remaining=years * YEAR - state.time)
        steps += 1
        collisions += sum(state.collisions_this_step.values())
        for name, seconds in timings.items():
            module_seconds[name] += seconds
        if perf_counter() - started - samples[-1]["wall_s"] >= 3:
            samples.append(snapshot())
            print(scenario, json.dumps(samples[-1]), flush=True)
    final = snapshot()
    recent = next(s for s in samples if s["wall_s"] >= max(0, final["wall_s"] - 6))
    rate = (final["year"] - recent["year"]) / (final["wall_s"] - recent["wall_s"])
    result = dict(
        scenario=scenario,
        seed=seed,
        target_year=years,
        **final,
        recent_years_per_second=rate,
        remaining_seconds_at_recent_rate=(years - final["year"]) / rate,
        completed=bool(state.time >= years * YEAR),
        samples=samples,
    )
    (folder / "summary.json").write_text(json.dumps(result, indent=2))
    print(
        "FINAL",
        scenario,
        json.dumps({k: v for k, v in result.items() if k != "samples"}),
        flush=True,
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--years", type=float, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scenarios", nargs="+", choices=SCENARIOS, default=SCENARIOS)
    args = parser.parse_args()
    output = PROJECT_ROOT / "results/environment_inputs" / f"probe_{time_ns()}"
    output.mkdir(parents=True)
    print(f"Output: {output}", flush=True)
    results = [
        probe(s, output, args.seconds, args.years, args.seed) for s in args.scenarios
    ]
    (output / "summary.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
