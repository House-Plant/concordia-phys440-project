"""Check saved state invariants and source preservation; write the study index."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
DATA = ROOT / "results/final_analysis_20261221"


def main():
    original = json.loads((DATA / "original_files_sha256.json").read_text())
    changed = [
        name
        for name, digest in original.items()
        if not (ROOT / name).exists()
        or hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest
    ]
    states = []
    for path in sorted((DATA / "cases").glob("*/state_year_*.npz")):
        with np.load(path) as snapshot:
            for population in ("active", "derelict", "debris"):
                counts = snapshot[population + "_counts"]
                masses = snapshot[population + "_total_mass_kg"]
                empty = np.abs(masses[counts == 0])
                states.append(
                    dict(
                        file=str(path.relative_to(ROOT)),
                        population=population,
                        minimum_count=int(counts.min()),
                        integer_counts=bool(np.issubdtype(counts.dtype, np.integer)),
                        finite_masses=bool(np.isfinite(masses).all()),
                        minimum_mass_kg=float(masses.min()),
                        maximum_empty_cell_mass_kg=float(empty.max())
                        if empty.size
                        else 0.0,
                    )
                )
    state_frame = pd.DataFrame(states)
    state_frame.to_csv(HERE / "tables/saved_state_invariant_checks.csv", index=False)
    invalid = state_frame[
        (state_frame.minimum_count < 0)
        | (~state_frame.integer_counts)
        | (~state_frame.finite_masses)
        | (state_frame.minimum_mass_kg < -1e-8)
        | (state_frame.maximum_empty_cell_mass_kg > 1e-7)
    ]
    planned = json.loads((DATA / "plan.json").read_text())
    complete = []
    failed = []
    running = []
    missing = []
    metadata_errors = []
    event_checks = []
    for case in planned:
        directory = DATA / "cases" / case["id"]
        p = directory / "summary.json"
        meta_path = directory / "metadata.json"
        if not p.exists():
            if meta_path.exists():
                meta = json.loads(meta_path.read_text())
                (running if meta.get("status") == "running" else failed).append(
                    case["id"]
                )
            else:
                missing.append(case["id"])
            continue
        meta = json.loads(meta_path.read_text())
        if meta["status"] != "complete":
            metadata_errors.append(case["id"])
        for key, expected in (
            ("collision_config", "tools.collision.full"),
            ("fragmentation_config", "tools.fragmentation.full"),
        ):
            if meta[key]["module_name"] != expected:
                metadata_errors.append(case["id"] + ":" + key)
        if meta.get("nfl_config", {}).get(
            "pmd_compliance_fraction", case.get("pmd", 0.9)
        ) != case.get("pmd", 0.9):
            metadata_errors.append(case["id"] + ":PMD changed")
        complete.append(json.loads(p.read_text()))
        env = pd.read_csv(directory / "environment.csv")
        classified_columns = [
            c
            for c in env
            if c.endswith("_events")
            and c.startswith(("catastrophic_", "noncatastrophic_"))
            and c != "catastrophic_intact_events"
        ]
        scheduled = int(env.collision_events.sum())
        attempted = int(env.collisions.sum())
        classified = int(env[classified_columns].sum().sum())
        skipped = int(env.skipped_events.sum())
        ledger_residuals = []
        for pop in ("active", "derelict", "debris"):
            observed = env[f"{pop}_mass_kg"] - env.iloc[0][f"{pop}_mass_kg"]
            budget = sum(
                env[f"{process}_delta_{pop}_mass_kg"].cumsum()
                for process in ("sourcesink", "fragmentation", "atmosphere")
            )
            ledger_residuals.append(float((observed - budget).abs().max()))
        event_checks.append(
            dict(
                case=case["id"],
                scheduled_events=scheduled,
                attempted_fragmentation_events=attempted,
                classified_processed_events=classified,
                skipped_events=skipped,
                event_count_residual=scheduled - skipped - classified,
                maximum_mass_ledger_residual_kg=max(ledger_residuals),
            )
        )
    new = pd.DataFrame(complete)
    event_frame = pd.DataFrame(event_checks)
    event_frame.to_csv(HERE / "tables/new_mass_and_event_checks.csv", index=False)
    event_errors = event_frame[event_frame.event_count_residual != 0]
    summary = dict(
        planned_runs=len(planned),
        completed_runs=len(complete),
        failed=failed,
        running=running,
        missing=missing,
        original_files_checked=len(original),
        changed_original_files=changed,
        saved_state_population_checks=len(states),
        invalid_state_checks=len(invalid),
        metadata_errors=metadata_errors,
        event_count_errors=len(event_errors),
        skipped_events_total=int(event_frame.skipped_events.sum()),
        maximum_new_mass_ledger_residual_kg=float(
            event_frame.maximum_mass_ledger_residual_kg.max()
        ),
        regression="193 passed with documented import bootstrap; unmodified checkout fails collection because physical.py lacks its NumPy import",
        import_shim="Study-only np global supplied to unchanged physical.py; no physical or integration settings silently changed",
    )
    (DATA / "final_validation.json").write_text(json.dumps(summary, indent=2) + "\n")
    if changed or len(invalid) or metadata_errors or len(event_errors):
        raise RuntimeError(summary)
    counts = new.groupby("suite").size().to_dict() if len(new) else {}
    half = new[(new.suite == "numerics") & (new.variant == "half_timestep")]
    quarter = new[(new.suite == "numerics") & (new.variant == "quarter_timestep")]
    critical = f"Half timestep: median final ≥1 mm count {half['debris_ge_0.001_m'].median() / 1e9:.3g} billion across {len(half)} runs."
    if len(quarter):
        critical += f" Quarter timestep: {quarter['debris_ge_0.001_m'].median() / 1e9:.3g} billion across {len(quarter)} runs."
    status = (
        "All planned runs completed."
        if not failed and not running and not missing
        else f"Study in progress: {len(running)} running, {len(missing)} queued, {len(failed)} failed. See raw logs."
    )
    readme = f"""# PHYS440 results and sensitivity study

**The important finding is numerical sensitivity:** the production settings do not yet have demonstrated trajectory convergence. {critical} The matching three-seed production baseline median is 4.43 billion. Post-launch large-debris growth persists in the timestep refinements for the tested 50-year/90% condition. The full PMD matrix has not been repeated at refined timesteps.

{status} There are {len(complete)} completed new full-backend runs, plus the independent full-horizon pilot and a native pySSEM reference evaluated at two ODE tolerances. The verified archived baseline contributes 60 realizations; reproductions are not counted as additional independent baseline seeds.

## Start here

- [Results dossier (PDF)](results_dossier.pdf): results, discussion, numerical and physical limitations, and figures.
- [Results and discussion (editable Markdown)](results_and_discussion.md).
- [Presentation/report review](presentation_and_report_review.md): specific findings and suggested slide wording.
- [Separate results supplement (PDF)](results_supplement.pdf), with [editable TeX](results_supplement.tex).
- [Suggested report sections](suggested_report_sections.tex): separate content; not inserted into the report.
- [Figures](figures/): PNG, vector PDF and SVG exports.
- [Slide figures](slide_figures/): larger labels and physical screens split across two figures.
- [Tables](tables/): per-run data, ensemble statistics, sensitivity ratios, regional outcomes and invariant checks.

## Coverage

| Study | Completed | Seed coverage |
| --- | ---: | --- |
| Existing baseline, reanalysed and source-audited | 60 | 10 per PMD/launch-duration setting |
| New baseline reproductions | {counts.get("growth", 0)} | Seed 42 in all six conditions; plus a separate 50+100 pilot |
| Numerical controls | {counts.get("numerics", 0)} | 3 seeds per control |
| Physical assumption screens | {counts.get("physics", 0)} | 1 seed each |
| Shell/age grid screens | {counts.get("grid", 0)} | 1 seed each |
| No launches from initialization | {counts.get("no_launch", 0)} | 3 seeds, observations at years 130 and 150 |
| Alternative launch projections | {counts.get("launch", 0)} | 1 seed each |
| Continuous constant launches for 200 years | {counts.get("continuous", 0)} | 1 seed |
| Fresh independent native pySSEM reference | 1 | Deterministic trajectory with fixed calibration seed |
| Tenfold tighter native ODE tolerances | 1 | Same physical reference and calibration table |

Numerical controls: half/quarter timestep, half tau exposure, double response samples, double response resolution, and changed response calibration seed. Physical screens: density, speed, planned lifetime, maximum active–inactive avoidance, small-background count, and disabling/debris–debris mechanism omissions. These ranges are sensitivity choices, not probability distributions. Length/A/M grid refinement, atmospheric time variability, interactions between physical parameters, broader PMD curves and a precisely estimated cascade threshold remain untested.

## Preservation and reproducibility

The study changed **none of the {len(original)} pre-existing files checked by hash**, including the user's renamed report. Source, active configs and original presentation were not edited. New scripts/configs/outputs are isolated here and under `results/final_analysis_20261221/`. No commit or push was made.

The stock checkout's `physical.py` uses `np` without importing NumPy. `launch.py` supplies only that missing module global while executing the unchanged source. `bootstrap/sitecustomize.py` applies the same shim to test subprocesses. This startup workaround is explicitly recorded; it is not a source fix. With it, **193 tests passed**. Without it, the original test invocation fails collection.

The archive audit checks code/input hashes against the original run and documents import relocations, observation-only telemetry and unused helper additions. All six seed-42 endpoint reproductions match the archive exactly; the physical settings match. See `results/final_analysis_20261221/archive_audit.json`.

The runners use the existing full collision, full fragmentation, shared atmosphere and source/sink modules. Two separate processes were used after checking resident memory and system memory pressure; their states and RNGs are separate. Production shell threading stays enabled. Broad screens use annual recording, while archived/pilot recordings are monthly; recording does not clip physics steps. Explicit launch cutoffs, endpoints and analysis-window boundaries are retained.

Reanalyse and rebuild these new study products from the repository root:

```sh
.venv/bin/python reports/final_analysis_20261221/analyze_study.py
.venv/bin/python reports/final_analysis_20261221/analyze_study.py --slides
.venv/bin/python reports/final_analysis_20261221/launch.py reports/final_analysis_20261221/static_diagnostics.py
uv run --no-project --with reportlab --with pillow python reports/final_analysis_20261221/build_dossier.py
.venv/bin/python reports/final_analysis_20261221/finalize_study.py
```

Run the simulation driver through `launch.py` to execute missing new cases; it skips completed case directories and preserves incomplete ones. For a completely fresh rerun, use a fresh output-directory copy rather than deleting evidence. Keep the raw baseline and new result directories when archiving the project: ignored `results/` files are local and are not automatically included in Git.

Compile `results_supplement.tex` from this study directory; the supplied PDF is already built. NPZ state exports contain joint inventories for analysis, rather than the complete random-generator state needed for an exact restart.

Raw logs include the initial import failure, pilot, complete regression result, per-case progress, native reference, source audit and final state/file-preservation validation. The Mac slept for an extended period despite an idle assertion; active compute timing excludes much of that sleep and concurrent-run timings are not clean performance benchmarks. Stronger display/idle assertions were subsequently used. Caffeinate assertions tied to the study end when its process exits.
"""
    (HERE / "README.md").write_text(readme)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
