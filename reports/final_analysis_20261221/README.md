# PHYS440 results and sensitivity study

**The important finding is numerical sensitivity:** the production settings do not yet have demonstrated trajectory convergence. Half timestep: median final ≥1 mm count 1.89 billion across 3 runs. Quarter timestep: 1.58 billion across 3 runs. The matching three-seed production baseline median is 4.43 billion. Post-launch large-debris growth persists in the timestep refinements for the tested 50-year/90% condition. The full PMD matrix has not been repeated at refined timesteps.

All planned runs completed. There are 46 completed new full-backend runs, plus the independent full-horizon pilot and a native pySSEM reference evaluated at two ODE tolerances. The verified archived baseline contributes 60 realizations; reproductions are not counted as additional independent baseline seeds.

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
| New baseline reproductions | 6 | Seed 42 in all six conditions; plus a separate 50+100 pilot |
| Numerical controls | 18 | 3 seeds per control |
| Physical assumption screens | 12 | 1 seed each |
| Shell/age grid screens | 3 | 1 seed each |
| No launches from initialization | 3 | 3 seeds, observations at years 130 and 150 |
| Alternative launch projections | 3 | 1 seed each |
| Continuous constant launches for 200 years | 1 | 1 seed |
| Fresh independent native pySSEM reference | 1 | Deterministic trajectory with fixed calibration seed |
| Tenfold tighter native ODE tolerances | 1 | Same physical reference and calibration table |

Numerical controls: half/quarter timestep, half tau exposure, double response samples, double response resolution, and changed response calibration seed. Physical screens: density, speed, planned lifetime, maximum active–inactive avoidance, small-background count, and disabling/debris–debris mechanism omissions. These ranges are sensitivity choices, not probability distributions. Length/A/M grid refinement, atmospheric time variability, interactions between physical parameters, broader PMD curves and a precisely estimated cascade threshold remain untested.

## Preservation and reproducibility

The study changed **none of the 258 pre-existing files checked by hash**, including the user's renamed report. Source, active configs and original presentation were not edited. New scripts/configs/outputs are isolated here and under `results/final_analysis_20261221/`. No commit or push was made.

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
