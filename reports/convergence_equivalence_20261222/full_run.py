"""Full 50+100-year individual/tau comparison using the existing study runner."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reports/final_analysis_20261221"))
import run_study  # noqa: E402


def main(case):
    run_study.OUT = ROOT / "results/convergence_equivalence_20261222/full"
    original_config = run_study.write_config
    original_controller = run_study.controller
    captured = []
    mode = case["model_mode"]

    def configuration(path, base, **overrides):
        name = Path(path).name
        if name == "core_config.py":
            base = f"tools.core.config.{mode}_config"
        elif name == "collision_config.py":
            base = f"tools.collision.config.{mode}_config"
        elif name == "fragmentation_config.py":
            base = "tools.fragmentation.config.individual_config"
        return original_config(path, base, **overrides)

    def build(*args, **kwargs):
        sim = original_controller(*args, **kwargs)
        assert sim.collision.config.module_name == "tools.collision.collision"
        assert (
            sim.fragmentation.config.module_name == "tools.fragmentation.fragmentation"
        )
        assert not sim.fragmentation.config.hybrid
        assert (
            sim.fragmentation.config.cdf_tables
            and sim.fragmentation.config.cached_pairs
        )
        assert sim.collision.config.hybrid == (mode == "tau")
        captured.append(sim)
        return sim

    run_study.write_config = configuration
    run_study.controller = build
    driver_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    run_study.run_one(case)
    sim = captured[0]
    run_study.write_json(
        run_study.OUT / "cases" / case["id"] / "numerical_diagnostics.json",
        dict(
            model_mode=mode,
            collision_tau_enabled=bool(sim.collision.config.hybrid),
            collision_leaped_events=int(getattr(sim.collision, "bulk_events", 0)),
            fragmentation_bulk_breakups=int(
                sim.fragmentation.totals.get("bulk_breakups", 0)
            ),
            driver_sha256=driver_hash,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=Path, required=True)
    args = parser.parse_args()
    main(json.loads(args.case.read_text()))
