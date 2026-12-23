"""Additional full-backend timestep runs, isolated from existing machinery.

Normal invocation orchestrates saved-output runs. Workers are executed through
the existing study-only NumPy import shim. No simulation source is edited.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "results/timestep_extension_20261222"
OLD = ROOT / "reports/final_analysis_20261221"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def plan():
    cases = []
    for seed in range(45, 52):
        for cap, variant in [(31250, "half_timestep"), (15625, "quarter_timestep")]:
            cases.append(
                dict(
                    id=f"numerics_{variant}_g50_p0.9_s{seed}",
                    suite="numerics",
                    kind="timestep_extension",
                    variant=variant,
                    seed=seed,
                    growth_years=50,
                    end_year=150,
                    pmd=0.9,
                    scenario="linear",
                    settings={"dt_max": cap},
                    max_wall_s=1800,
                )
            )
    for cap in [62500, 15625]:
        for seed in [42, 43, 44]:
            cases.append(
                dict(
                    id=f"collision_ssa_dt{cap}_g50_p0.9_s{seed}",
                    suite="numerics",
                    kind="tau_control",
                    variant="collision_ssa",
                    seed=seed,
                    growth_years=50,
                    end_year=150,
                    pmd=0.9,
                    scenario="linear",
                    settings={"dt_max": cap},
                    collision_hybrid=False,
                    max_wall_s=1800,
                )
            )
    return cases


def worker(case_path):
    sys.path.insert(0, str(OLD))
    import run_study

    case = json.loads(case_path.read_text())
    run_study.OUT = OUT
    original = run_study.write_config

    def configured(path, base, **values):
        if Path(path).name == "collision_config.py" and "collision_hybrid" in case:
            values["hybrid"] = case["collision_hybrid"]
        return original(path, base, **values)

    run_study.write_config = configured
    original_controller = run_study.controller
    captured = []

    def observed_controller(*args, **kwargs):
        simulation = original_controller(*args, **kwargs)
        captured.append(simulation)
        return simulation

    run_study.controller = observed_controller
    driver_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    run_study.run_one(case)
    simulation = captured[0]
    collision = simulation.collision
    write(
        OUT / "cases" / case["id"] / "numerical_diagnostics.json",
        dict(
            worker_driver_sha256=driver_hash,
            collision_tau_enabled=bool(collision.config.hybrid),
            collision_leaped_events=int(getattr(collision, "bulk_events", 0)),
            fragmentation_bulk_breakups=int(
                simulation.fragmentation.totals.get("bulk_breakups", 0)
            ),
            note="Observation after completion only; no extra random draws. Earlier pilot workers and archived runs lack this additional counter.",
        ),
    )


def orchestrate(stage):
    OUT.mkdir(parents=True, exist_ok=True)
    cases = plan()
    if not (OUT / "plan.json").exists():
        write(OUT / "plan.json", cases)
        paths = [
            *ROOT.glob("src/**/*.py"),
            *ROOT.glob("data/raw/*.csv"),
            *OLD.glob("*.py"),
            ROOT / "scripts/experiments/common.py",
        ]
        write(
            OUT / "source_before.json",
            {
                str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in paths
                if p.is_file()
            },
        )
    else:
        assert json.loads((OUT / "plan.json").read_text()) == cases
    pilots = {
        "numerics_half_timestep_g50_p0.9_s45",
        "numerics_quarter_timestep_g50_p0.9_s45",
        "collision_ssa_dt62500_g50_p0.9_s42",
    }
    selected = [c for c in cases if stage != "pilot" or c["id"] in pilots]
    if stage == "refinement":
        selected = [c for c in selected if c["kind"] == "timestep_extension"]
    pending = []
    for case in selected:
        directory = OUT / "cases" / case["id"]
        if directory.exists():
            meta = directory / "metadata.json"
            if (
                meta.exists()
                and json.loads(meta.read_text()).get("status") == "complete"
            ):
                continue
            raise RuntimeError(
                f"Existing incomplete case retained; inspect it before rerunning: {directory}"
            )
        path = OUT / "case_inputs" / (case["id"] + ".json")
        write(path, case)
        pending.append((case, path))
    print(json.dumps(dict(stage=stage, new_runs=len(pending), workers=2)), flush=True)
    started = time.perf_counter()
    awake = subprocess.Popen(
        ["caffeinate", "-ims", "-w", str(__import__("os").getpid())]
    )

    def execute(item):
        case, case_path = item
        log_path = OUT / "logs" / (case["id"] + ".log")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w") as stream:
            result = subprocess.run(
                [
                    str(ROOT / ".venv/bin/python"),
                    "-u",
                    str(OLD / "launch.py"),
                    str(Path(__file__).resolve()),
                    "--worker",
                    str(case_path),
                ],
                stdout=stream,
                stderr=subprocess.STDOUT,
                timeout=1900,
            )
        meta_path = OUT / "cases" / case["id"] / "metadata.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        status = (
            "complete"
            if result.returncode == 0 and meta.get("status") == "complete"
            else "failed"
        )
        return dict(
            id=case["id"],
            status=status,
            returncode=result.returncode,
            wall_s=meta.get("wall_s"),
            reached_year=meta.get("reached_year"),
        )

    statuses = []
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {pool.submit(execute, item): item[0]["id"] for item in pending}
            remaining = set(futures)
            while remaining:
                done, remaining = wait(
                    remaining, timeout=25, return_when=FIRST_COMPLETED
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
                progress = []
                for case, _ in pending:
                    if any(s["id"] == case["id"] for s in statuses):
                        continue
                    log = OUT / "logs" / (case["id"] + ".log")
                    if log.exists():
                        lines = log.read_text().splitlines()
                        if lines:
                            progress.append(dict(id=case["id"], latest=lines[-1][:260]))
                print(
                    json.dumps(
                        dict(
                            elapsed_s=round(time.perf_counter() - started),
                            finished=len(statuses),
                            running=progress,
                        )
                    ),
                    flush=True,
                )
    finally:
        awake.terminate()
        awake.wait()
    write(
        OUT / f"completed_{stage}.json",
        dict(wall_s=time.perf_counter() - started, statuses=statuses),
    )
    if any(s["status"] != "complete" for s in statuses):
        raise SystemExit("One or more cases failed; incomplete results are excluded.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", type=Path)
    parser.add_argument(
        "--stage", choices=["pilot", "refinement", "all"], default="pilot"
    )
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
    else:
        orchestrate(args.stage)
