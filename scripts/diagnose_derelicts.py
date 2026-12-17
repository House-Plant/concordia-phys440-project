"""Read-only physics instrumentation; write diagnostics to a separate directory.

Example: uv run python scripts/diagnose_derelicts.py --seed 43 --output results/derelict_diagnostics/seed43
No extra random draws or timestep clipping at observation times. Source/mass
transfers are measured after the original methods complete. In threaded breakup
sampling, observe only each worker's own shell, not concurrently changing totals.
"""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from benchmark_simulation import build, checkpoint, summary

YEAR = 31557600.0
LINEAR = "src/tools/sourcesink/config/linear_config.py"
NONE = "src/tools/sourcesink/config/none_config.py"


def derelicts(state):
    return int(state.derelict_counts.sum()), float(state.derelict_total_mass_kg.sum())


class DerelictAudit:
    def __init__(self, simulation):
        self.sim = simulation
        self.initial_count, self.initial_mass = derelicts(simulation.state)
        self.totals = dict.fromkeys(
            (
                "retirement_additions",
                "retirement_mass_kg",
                "disabled_additions",
                "disabled_mass_kg",
                "collision_removals",
                "collision_removed_mass_kg",
                "atmosphere_removals",
                "atmosphere_removed_mass_kg",
                "cratering_mass_kg",
            ),
            0.0,
        )
        ns, nl, _ = simulation.state.debris_counts.shape
        self.removed_count = np.zeros(ns, dtype=np.int64)
        self.removed_mass = np.zeros(ns)
        self.disabled_count = np.zeros(ns, dtype=np.int64)
        self.disabled_mass = np.zeros(ns)
        self.active_crater = np.zeros(ns)
        self.catastrophic = np.zeros((ns, nl), dtype=np.int64)
        self.scheduled_by_length = np.zeros(nl, dtype=np.int64)
        self.catastrophic_by_length = np.zeros(nl, dtype=np.int64)
        self.max_mass_residual_kg = 0.0
        self.max_fragmentation_mass_residual_kg = 0.0
        model = simulation.fragmentation
        self.original_fragmentation = model.step
        self.original_remove = model.remove_objects
        self.original_crater = model.crater_target
        self.original_pair = model.process_collision_pair
        model.step = self.fragmentation_step
        model.remove_objects = self.remove_objects
        model.crater_target = self.crater_target
        model.process_collision_pair = self.collision_pair
        self.original_atmosphere = simulation.atmosphere.step
        simulation.atmosphere.step = self.atmosphere_step

    def install_source(self):
        self.original_source = self.sim.sourcesink.step
        self.sim.sourcesink.step = self.source_step

    def source_step(self, state):
        count, mass = derelicts(state)
        result = self.original_source(state)
        after_count, after_mass = derelicts(state)
        self.totals["retirement_additions"] += after_count - count
        self.totals["retirement_mass_kg"] += after_mass - mass
        return result

    def remove_objects(self, state, entity, number, rng, tally):
        mass = self.original_remove(state, entity, number, rng, tally)
        if entity[0] == "derelict":
            self.removed_count[entity[1]] += number
            self.removed_mass[entity[1]] += mass
        return mass

    def crater_target(
        self, state, target, projectile, mt, crater, events, rng, debris, tally
    ):
        shell = target[1]
        before_count = int(state.derelict_counts[shell].sum())
        before_mass = float(state.derelict_total_mass_kg[shell].sum())
        result = self.original_crater(
            state, target, projectile, mt, crater, events, rng, debris, tally
        )
        if target[0] == "active":
            self.active_crater[shell] += events * crater
            self.disabled_count[shell] += (
                int(state.derelict_counts[shell].sum()) - before_count
            )
            # Incoming disabled spacecraft mass AFTER its disabling-hit erosion.
            self.disabled_mass[shell] += (
                float(state.derelict_total_mass_kg[shell].sum()) - before_mass
            )
        return result

    def collision_pair(self, state, a, b, events, rng, debris, tally):
        before = tally["catastrophic_events"]
        result = self.original_pair(state, a, b, events, rng, debris, tally)
        if {a[0], b[0]} == {"derelict", "debris"}:
            fragment = a if a[0] == "debris" else b
            self.catastrophic[fragment[1], fragment[2]] += (
                tally["catastrophic_events"] - before
            )
        return result

    def fragmentation_step(self, state):
        before_count, before_mass = derelicts(state)
        for array in (
            self.removed_count,
            self.removed_mass,
            self.disabled_count,
            self.disabled_mass,
            self.active_crater,
            self.catastrophic,
        ):
            array.fill(0)
        scheduled = np.zeros_like(self.scheduled_by_length)
        for (a, b), number in state.collisions_this_step.items():
            if {a[0], b[0]} == {"derelict", "debris"}:
                fragment = a if a[0] == "debris" else b
                scheduled[fragment[2]] += number
        result = self.original_fragmentation(state)
        tally = self.sim.fragmentation.last_step
        actual = tally["events_by_type"].get("derelict-debris", [0, 0])
        # Only infer per-size noncatastrophic counts if all scheduled D/debris
        # impacts were processed, avoiding attribution of skipped pairs as hits.
        assert int(scheduled.sum()) == sum(actual)
        assert int(self.catastrophic.sum()) == actual[0]
        assert int(self.removed_count.sum()) == tally["destroyed_derelict"]
        assert int(self.disabled_count.sum()) == tally["disabled_satellites"]
        after_count, after_mass = derelicts(state)
        assert (
            after_count
            == before_count + self.disabled_count.sum() - self.removed_count.sum()
        )
        # The shared tally includes both active-target and derelict-target
        # craters. Subtract the separately observed active-target contribution.
        crater_mass = tally["satellite_crater_mass_kg"] - self.active_crater.sum()
        predicted = (
            before_mass
            + self.disabled_mass.sum()
            - self.removed_mass.sum()
            - crater_mass
        )
        residual = abs(predicted - after_mass)
        self.max_fragmentation_mass_residual_kg = max(
            self.max_fragmentation_mass_residual_kg, residual
        )
        np.testing.assert_allclose(predicted, after_mass, rtol=1e-10, atol=1e-5)
        self.totals["disabled_additions"] += int(self.disabled_count.sum())
        self.totals["disabled_mass_kg"] += float(self.disabled_mass.sum())
        self.totals["collision_removals"] += int(self.removed_count.sum())
        self.totals["collision_removed_mass_kg"] += float(self.removed_mass.sum())
        self.totals["cratering_mass_kg"] += float(crater_mass)
        self.scheduled_by_length += scheduled
        self.catastrophic_by_length += self.catastrophic.sum(0)
        return result

    def atmosphere_step(self, state):
        before_count, before_mass = derelicts(state)
        result = self.original_atmosphere(state)
        after_count, after_mass = derelicts(state)
        self.totals["atmosphere_removals"] += before_count - after_count
        self.totals["atmosphere_removed_mass_kg"] += before_mass - after_mass
        return result

    def snapshot(self):
        result = summary(self.sim)
        total = self.totals
        expected_count = (
            self.initial_count
            + total["retirement_additions"]
            + total["disabled_additions"]
            - total["collision_removals"]
            - total["atmosphere_removals"]
        )
        expected_mass = (
            self.initial_mass
            + total["retirement_mass_kg"]
            + total["disabled_mass_kg"]
            - total["collision_removed_mass_kg"]
            - total["atmosphere_removed_mass_kg"]
            - total["cratering_mass_kg"]
        )
        assert result["derelict"] == expected_count
        residual = abs(result["derelict_mass_kg"] - expected_mass)
        self.max_mass_residual_kg = max(self.max_mass_residual_kg, residual)
        np.testing.assert_allclose(
            result["derelict_mass_kg"], expected_mass, rtol=1e-10, atol=1e-4
        )
        result.update(total)
        result["mean_derelict_mass_kg"] = (
            result["derelict_mass_kg"] / result["derelict"]
            if result["derelict"]
            else None
        )
        result["size_impacts"] = self.scheduled_by_length.tolist()
        result["size_catastrophic"] = self.catastrophic_by_length.tolist()
        return result

    def uninstall(self):
        for name in (
            "step",
            "remove_objects",
            "crater_target",
            "process_collision_pair",
        ):
            delattr(self.sim.fragmentation, name)
        del self.sim.atmosphere.step
        del self.sim.sourcesink.step


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=43)
    parser.add_argument("--growth-years", type=float, default=50)
    parser.add_argument("--nfl-years", type=float, default=100)
    parser.add_argument("--launch-config", default=LINEAR)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    sim = build(args.seed)
    audit = DerelictAudit(sim)
    history = [audit.snapshot()]
    start = last = perf_counter()
    next_snapshot = YEAR
    for end, source in (
        (args.growth_years, args.launch_config),
        (args.growth_years + args.nfl_years, NONE),
    ):
        sim.module_swap(overload_launch_config_path=source)
        audit.install_source()
        while sim.state.time < end * YEAR:
            sim.step(time_remaining=end * YEAR - sim.state.time)
            if sim.state.time >= next_snapshot or sim.state.time == end * YEAR:
                history.append(audit.snapshot())
                next_snapshot = sim.state.time + YEAR
            if perf_counter() - last >= 15:
                print(
                    json.dumps({"wall_s": perf_counter() - start, **audit.snapshot()}),
                    flush=True,
                )
                last = perf_counter()
    final = audit.snapshot()
    shell_counts = sim.state.derelict_counts.sum(1)
    shell_masses = sim.state.derelict_total_mass_kg.sum(1)
    shell_means = np.divide(
        shell_masses,
        shell_counts,
        out=np.zeros_like(shell_masses),
        where=shell_counts > 0,
    )
    paths = list(Path("src/tools/acceleration").glob("*.py")) + [
        Path(args.launch_config),
        Path(NONE),
    ]
    result = {
        "seed": args.seed,
        "growth_years": args.growth_years,
        "nfl_years": args.nfl_years,
        "launch_config": args.launch_config,
        "initial_count": audit.initial_count,
        "initial_mass_kg": audit.initial_mass,
        "wall_s": perf_counter() - start,
        "pmd": sim.sourcesink.pmd_compliance_fraction,
        "lifetime_years": sim.sourcesink.operational_lifetime_years,
        "history": history,
        "final": final,
        "max_mass_ledger_residual_kg": audit.max_mass_residual_kg,
        "max_fragmentation_mass_residual_kg": audit.max_fragmentation_mass_residual_kg,
        "collision_types": sim.fragmentation.totals["events_by_type"],
        "skipped_events": sim.fragmentation.totals["skipped_events"],
        "length_edges_m": sim.state.length_edges_m.tolist(),
        "final_shells": {
            "lower_altitude_km": (sim.state.shell_edges_m[:-1] / 1000).tolist(),
            "derelicts": shell_counts.tolist(),
            "mass_kg": shell_masses.tolist(),
            "mean_mass_kg": shell_means.tolist(),
        },
        "sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
        "notes": [
            "Fresh seeded experiment; not a reconstruction from the saved CSV.",
            "Disabled spacecraft enter the mass budget after their disabling-hit erosion.",
            "Existing-derelict cratering is independent of destruction and reentry.",
            "Per-size scheduled impacts reconcile exactly to executed D/debris events.",
        ],
    }
    (args.output / "diagnostics.json").write_text(json.dumps(result, indent=2) + "\n")
    audit.uninstall()
    checkpoint(sim, args.output / "final.pkl")
    print(
        json.dumps({"completed": True, "wall_s": result["wall_s"], **final}), flush=True
    )


if __name__ == "__main__":
    main()
