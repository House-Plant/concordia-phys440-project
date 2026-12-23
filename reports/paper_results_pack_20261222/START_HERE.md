# Short paper results pack

Start with **[paper_insert_preview.pdf](paper_insert_preview.pdf)**. It contains a three-page draft of Data and Calculations, Results, and Discussion and Conclusions, with one figure and one six-row table. The report and simulation machinery have not been edited.

## Put these into the paper

| Existing report section | File to insert |
| --- | --- |
| Experimental Procedure | Replace the future-tense plan with `latex/experimental_procedure_body.tex` |
| Data and Calculations | `latex/data_and_calculations_body.tex` |
| Results | `latex/results_body.tex` (includes the figure and table) |
| Discussion and Conclusions | `latex/discussion_body.tex`, then `latex/conclusion_body.tex` |

The procedure replacement matters: the existing text promises 200-year regional experiments and a 50% cascade threshold. Those claims do not describe the selected evidence. The completed baseline is 30 or 50 launch years **plus 100 no-launch years**, with ten seeds per condition, and global population diagnostics.

From the current report directory, add this before `\begin{document}`:

```latex
\input{../paper_results_pack_20261222/latex/setup.tex}
```

Then use the corresponding input under each existing heading. For example:

```latex
\section{Results}
\input{../paper_results_pack_20261222/latex/results_body.tex}
```

The body files contain no section headings, so they can also be pasted directly. Their figure/table paths use `\PaperResultsDir`. If copying the folder into Overleaf beside `main.tex`, set the macro **before** loading setup:

```latex
\newcommand{\PaperResultsDir}{paper_results_pack_20261222}
\input{paper_results_pack_20261222/latex/setup.tex}
```

Keep the `figures`, `tables`, and `latex` paths together. `setup.tex` adds `graphicx` and `booktabs`. The current report also has pre-existing uses of `[H]` and `\multirow`; those require `\usepackage{float,multirow}`. Its legacy `random_number_collision.png` needs to be copied into the report directory or given its correct path. These existing compile issues have not been changed here. The standalone preview compiles independently.

## Evidence to keep nearby

- **[calculation_notes.pdf](calculation_notes.pdf)**: definitions, worked examples, numerical-control table, reference comparison, and interpretive limits. This is supporting material; do not paste it all into the paper.
- **`figures/post_launch_growth.pdf`**: vector paper figure; PNG and SVG are also supplied.
- **`tables/main_results_table.tex` and `.csv`**: paper table, caption and unrounded underlying statistics.
- **`data/`**: frozen extracts and recalculated quantities; [DATA_DICTIONARY.md](DATA_DICTIONARY.md) explains the files and units.
- **[evidence_map.csv](evidence_map.csv)**: each main claim mapped to its supporting calculation and limitation.

The core calculations are per-realization growth ratios, final 50-year net rates, catastrophic-event rates, ensemble summaries, fragmentation/removal budgets, expected launch totals, timestep endpoint comparisons, and the pySSEM inactive-population ratio. All are supplied. No further simulation is needed to write this version of the paper.

## What the evidence supports

Within the baseline model, higher PMD reduces median growth, while the longer launch history retains century growth at all tested compliance levels. Report absolute magnitudes with the timestep caveat: the small refinement ensembles do **not** establish convergence. Growing-realization counts are descriptive, not probabilities of permanent runaway. The native comparison is a model discrepancy, not an accuracy validation.

The baseline consists of 60 previously archived optimized-backend runs, audited against the current full code; all six current-full seed-42 reproductions match their archived endpoints. They are not added to the sample size. The timestep dataset contains the three matching baseline seeds and six smaller-cap runs. Only the 50-year, 90% native reference was freshly reproduced; five other native conditions are saved references. The study-only NumPy import shim used to run current modules is documented in `provenance.json` and the wider study. The scripts in this pack read saved numbers without importing simulation modules.

## Recalculate or rebuild

From the repository root, using the existing analysis environment:

```sh
.venv/bin/python reports/paper_results_pack_20261222/prepare_assets.py
.venv/bin/python reports/paper_results_pack_20261222/build_documents.py
```

The first command recalculates the CSV summaries, paper table, and figure from the frozen inputs. It needs NumPy, pandas and Matplotlib. The second compiles both PDFs with `pdflatex` and updates the manifest. Neither runs a simulation nor edits report/source files. The pack can be moved elsewhere; use any Python environment with those three packages and a TeX installation. Build files go to a separate results directory in this checkout, or to a temporary directory when moved.

`prepare_assets.py --extract --repo /path/to/repository` is an optional refresh from the original saved outputs; it requires the original raw study directories. Ordinary regeneration uses the included extracts alone. `provenance.json` records SHA-256 hashes of the original source outputs; `assets_manifest.json` records the delivered pack files.

The draft uses your existing model terminology and reports the selected calculations. Retain the paper's existing model citations; no new literature search or bibliographic claims are introduced by this pack.
