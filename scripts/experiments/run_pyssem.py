"""Run independent pySSEM scenarios and compare with saved stochastic ensembles."""

import argparse
import json
from pathlib import Path
from time import sleep, time_ns

import numpy as np

from tools.validation.pyssem import (
    ROOT,
    collect_scenarios,
    matrix_scenarios,
    physical_key,
    run_reference,
    write_json,
)
from tools.validation.pyssem_comparison import compare_scenario


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suites",
        type=Path,
        nargs="*",
        help="Completed experiment suite directories or suite.json files",
    )
    parser.add_argument(
        "--matrix",
        nargs="+",
        choices=("growth", "no_launch", "launch_models", "all"),
        help="Generate current default scenarios without requiring completed research runs",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="New output directory; never overwrites an existing directory",
    )
    parser.add_argument(
        "--cache", type=Path, default=ROOT / "results/pyssem/calibration"
    )
    parser.add_argument(
        "--models",
        nargs="+",
        choices=("none", "constant", "linear", "moderate", "high"),
    )
    parser.add_argument("--growth-years", nargs="+", type=float)
    parser.add_argument("--pmd", nargs="+", type=float)
    parser.add_argument(
        "--minimum-length",
        type=float,
        default=0.001,
        help="Reference fragment cutoff in metres (default: full project cutoff, 0.001)",
    )
    parser.add_argument("--calibration-seed", type=int, default=731)
    parser.add_argument("--interval-years", type=float, default=1 / 12)
    parser.add_argument("--rtol", type=float, default=1e-6)
    parser.add_argument("--atol", type=float, default=1e-6)
    parser.add_argument("--altitudes", nargs="+", type=float, default=[350, 550, 1200])
    parser.add_argument(
        "--region-half-width",
        type=float,
        default=50,
        help="Plot complete shells in altitude +/- this many km (default: 50)",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--from-launch-cutoff",
        action="store_true",
        help="Initialize from the verified stochastic ensemble mean at launch cessation",
    )
    parser.add_argument(
        "--snapshot-cache", type=Path, default=ROOT / "results/pyssem/cutoff_states"
    )
    parser.add_argument(
        "--prepared-cutoffs",
        type=Path,
        help="Use previously reconstructed per-scenario *_initial.npz / .json files",
    )
    parser.add_argument(
        "--wait-for-prepared",
        action="store_true",
        help="Wait for a separate cutoff reconstruction process",
    )
    args = parser.parse_args()
    if args.from_launch_cutoff and not args.suites:
        parser.error("--from-launch-cutoff requires saved completed experiment suites")
    if (
        args.prepared_cutoffs or args.wait_for_prepared
    ) and not args.from_launch_cutoff:
        parser.error("Prepared cutoff options require --from-launch-cutoff")
    if args.wait_for_prepared and not args.prepared_cutoffs:
        parser.error("--wait-for-prepared requires --prepared-cutoffs")
    if args.suites and args.matrix:
        parser.error("Choose saved experiment suites or --matrix, not both.")
    for name in (
        "minimum_length",
        "interval_years",
        "rtol",
        "atol",
        "region_half_width",
    ):
        if getattr(args, name) <= 0:
            parser.error(f"--{name.replace('_', '-')} must be positive")
    if args.suites:
        groups = collect_scenarios(args.suites)
    else:
        suites = args.matrix or ["growth"]
        if "all" in suites:
            suites = ["growth", "no_launch", "launch_models"]
        groups = matrix_scenarios(suites)
    selected = {}
    for key, group in groups.items():
        metadata = group["metadata"]
        if args.models and metadata["scenario"] not in args.models:
            continue
        if args.growth_years and metadata["growth_years"] not in args.growth_years:
            continue
        if args.pmd and metadata["pmd"] not in args.pmd:
            continue
        selected[key] = group
    if not selected:
        parser.error("No scenarios match the requested filters.")
    manifest = dict(
        initialization_protocol="launch_cutoff_ensemble_mean"
        if args.from_launch_cutoff
        else "original_initial_environment",
        reference_count=len(selected),
        minimum_length_m=args.minimum_length,
        scenarios=[
            dict(
                physical_key=key,
                scenario=g["metadata"]["scenario"],
                growth_years=g["metadata"]["growth_years"],
                nfl_years=g["metadata"]["nfl_years"],
                pmd=g["metadata"]["pmd"],
                stochastic_cases=len(g["cases"]),
            )
            for key, g in selected.items()
        ],
    )
    if args.dry_run:
        print(json.dumps(manifest, indent=2))
        return
    output = (
        args.output or ROOT / "results/pyssem" / f"reference_{time_ns()}"
    ).resolve()
    output.mkdir(parents=True)
    write_json(output / "suite.json", manifest)
    print(f"Writing {len(selected)} independent references to {output}", flush=True)
    ordered = (
        sorted(
            selected.values(),
            key=lambda g: (g["metadata"]["growth_years"], g["metadata"]["pmd"]),
        )
        if args.from_launch_cutoff
        else selected.values()
    )
    for group in ordered:
        metadata = group["metadata"]
        label = (
            f"{metadata['scenario']}_g{metadata['growth_years']:g}_"
            f"pmd{metadata['pmd']:g}_{physical_key(metadata)[:8]}"
        )
        directory = output / label
        print(f"\nBuilding/running {label}", flush=True)
        extra = {}
        if args.from_launch_cutoff:
            if args.prepared_cutoffs:
                snapshot = args.prepared_cutoffs / (label + "_initial.npz")
                report = snapshot.with_suffix(".json")
                while args.wait_for_prepared and not report.exists():
                    print(
                        f"Waiting for verified cutoff populations: {label}", flush=True
                    )
                    sleep(10)
                with np.load(snapshot, allow_pickle=False) as saved:
                    initial = {name: saved[name].copy() for name in saved.files}
                initialization = json.loads(report.read_text())
                if set(initialization["source_cases"]) != {
                    case["path"] for case in group["cases"]
                }:
                    raise ValueError(
                        "Cutoff populations belong to a different realization ensemble"
                    )
            else:
                from tools.validation.pyssem_nfl import prepare_cutoff

                initial, initialization = prepare_cutoff(group, args.snapshot_cache)
            extra = dict(
                initial=initial,
                initialization=initialization,
                start_year=metadata["growth_years"],
            )
        run_reference(
            group,
            directory,
            args.cache.resolve(),
            args.minimum_length,
            args.calibration_seed,
            args.interval_years,
            args.rtol,
            args.atol,
            **extra,
        )
        compare_scenario(directory, group, args.altitudes, args.region_half_width)
        print(f"Completed {directory}", flush=True)
    print(f"\nFinished: {output}", flush=True)


if __name__ == "__main__":
    main()
