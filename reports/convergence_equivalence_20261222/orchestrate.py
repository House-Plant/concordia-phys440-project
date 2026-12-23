"""Process-isolated convergence experiment batches with resumable outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "results/convergence_equivalence_20261222"
LAUNCH = ROOT / "reports/final_analysis_20261221/launch.py"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    temporary.replace(path)


def conditional_case(year, mode, cap, epsilon=0.005, n=128):
    return dict(
        id=f"state{year}_{mode}_dt{cap:g}_eps{epsilon:g}_n{n}",
        mode=mode,
        cap_s=cap,
        epsilon=epsilon,
        checkpoint_year=year,
        duration_s=6250000.0,
        seeds=list(range(10000, 10000 + n)),
        max_replicate_wall_s=600,
        kind="conditional",
    )


def full_case(mode, cap, seed, cohort):
    return dict(
        id=f"{cohort}_{mode}_dt{cap:g}_g50_p0.9_s{seed}",
        kind="full",
        model_mode=mode,
        variant=mode,
        suite="convergence",
        scenario="linear",
        growth_years=50,
        pmd=0.9,
        end_year=150,
        seed=seed,
        settings={"dt_max": cap},
        max_wall_s=3600,
    )


def matrix(stage):
    if stage == "pilot_full":
        return [
            full_case(mode, 62500.0, seed, "pilot")
            for seed in [9000, 9001]
            for mode in ["individual", "tau"]
        ]
    if stage == "conditional":
        cases = []
        for year in [100, 150]:
            for cap in [62500.0, 31250.0, 15625.0, 7812.5]:
                for mode in ["individual", "tau"]:
                    cases.append(conditional_case(year, mode, cap))
            for cap in [62500.0, 15625.0]:
                for epsilon in [0.0025, 0.00005, 0.0000005]:
                    cases.append(conditional_case(year, "tau", cap, epsilon))
        return cases
    if stage == "full":
        return [
            full_case(mode, cap, seed, "main")
            for cap, n in [(62500.0, 16), (15625.0, 8)]
            for seed in range(20000, 20000 + n)
            for mode in ["individual", "tau"]
        ]
    raise ValueError(stage)


def directory(case):
    if case["kind"] == "full":
        return OUT / "full/cases" / case["id"]
    return OUT / "conditional" / case["id"]


def main(stage, workers, after_pilot=False):
    OUT.mkdir(parents=True, exist_ok=True)
    if after_pilot:
        waiting = time.perf_counter()
        while not (OUT / "completed_pilot_full.json").exists():
            if time.perf_counter() - waiting > 3700:
                raise TimeoutError(
                    "Complete-trajectory pilot did not finish within its budget"
                )
            print(
                "Waiting for complete-trajectory pilot before starting main ensemble",
                flush=True,
            )
            time.sleep(15)
        pilot = json.loads((OUT / "completed_pilot_full.json").read_text())
        assert all(row.get("status") == "complete" for row in pilot["statuses"])
    cases = matrix(stage)
    plan_path = OUT / f"plan_{stage}.json"
    if plan_path.exists():
        assert json.loads(plan_path.read_text()) == cases
    else:
        write(plan_path, cases)
    before = OUT / "source_before.json"
    if not before.exists():
        paths = [
            *ROOT.glob("src/**/*.py"),
            *ROOT.glob("data/raw/*.csv"),
            *ROOT.glob("scripts/experiments/*.py"),
            *ROOT.glob("reports/final_analysis_20261221/*.py"),
        ]
        write(
            before,
            {
                str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in paths
                if p.is_file()
            },
        )
    pending = []
    for case in cases:
        folder = directory(case)
        if folder.exists():
            metadata = folder / "metadata.json"
            if (
                metadata.exists()
                and json.loads(metadata.read_text()).get("status") == "complete"
            ):
                continue
            raise RuntimeError(f"Incomplete previous attempt retained: {folder}")
        path = OUT / "case_inputs" / (case["id"] + ".json")
        write(path, case)
        pending.append((case, path))
    print(
        json.dumps(dict(stage=stage, cases=len(pending), workers=workers)), flush=True
    )
    start = time.perf_counter()
    awake = subprocess.Popen(["caffeinate", "-ims", "-w", str(os.getpid())])

    def execute(item):
        case, path = item
        log = OUT / "logs" / (case["id"] + ".log")
        log.parent.mkdir(exist_ok=True)
        script = HERE / ("full_run.py" if case["kind"] == "full" else "conditional.py")
        limit = 3700 if case["kind"] == "full" else 21600
        with log.open("w") as stream:
            result = subprocess.run(
                [
                    str(ROOT / ".venv/bin/python"),
                    "-u",
                    str(LAUNCH),
                    str(script),
                    "--case",
                    str(path),
                ],
                stdout=stream,
                stderr=subprocess.STDOUT,
                timeout=limit,
            )
        metadata_path = directory(case) / "metadata.json"
        meta = json.loads(metadata_path.read_text()) if metadata_path.exists() else {}
        return dict(
            id=case["id"],
            returncode=result.returncode,
            status=meta.get("status", "failed"),
            wall_s=meta.get("wall_s"),
        )

    statuses = []
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(execute, item): item[0]["id"] for item in pending}
            remaining = set(futures)
            while remaining:
                done, remaining = wait(
                    remaining, timeout=30, return_when=FIRST_COMPLETED
                )
                for future in done:
                    try:
                        row = future.result()
                    except Exception as error:
                        row = dict(
                            id=futures[future], status="failed", error=repr(error)
                        )
                    statuses.append(row)
                    print(json.dumps(row), flush=True)
                write(OUT / f"status_{stage}.json", statuses)
                print(
                    json.dumps(
                        dict(
                            stage=stage,
                            elapsed_s=round(time.perf_counter() - start),
                            finished=len(statuses),
                            total=len(pending),
                        )
                    ),
                    flush=True,
                )
    finally:
        awake.terminate()
        awake.wait()
    write(
        OUT / f"completed_{stage}.json",
        dict(wall_s=time.perf_counter() - start, statuses=statuses),
    )
    if any(s.get("status") != "complete" or s.get("returncode") != 0 for s in statuses):
        raise SystemExit(
            "Incomplete/failed cases retained; they cannot enter complete-study claims."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--stage", choices=["pilot_full", "conditional", "full"], required=True
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--after-pilot", action="store_true")
    args = parser.parse_args()
    main(args.stage, args.workers, args.after_pilot)
