# Data definitions

Counts are global totals over all simulated shells (200–2000 km). Length thresholds apply to **debris fragments**, excluding active and derelict intact objects. The tracked length domain ends at 100 m. Time is elapsed simulation years of 31,557,600 s. PMD is a fraction, not a percent, in the CSVs. Rates are per year. CSV values retain computational precision; round only for presentation.

## Frozen inputs

| File in `data/` | Rows | Meaning |
| --- | ---: | --- |
| `baseline_snapshots.csv` | 180 | 60 runs × launch cutoff, final-window start, and final epoch |
| `numerical_endpoints.csv` | 9 | Three caps × seeds 42–44; 50 launch years, 90% PMD, final year 150 |
| `native_reference.csv` | 6 | Saved native references and original ten-seed comparison statistics |
| `reference_tolerance.csv` | 2 | Fresh nominal/tighter native endpoints for 50 launch years and 90% PMD |
| `experiment_parameters.json` | — | Selected protocol, units, inputs and summary conventions |

`baseline_snapshots.csv` keys are `growth_years,pmd,seed,role`. For a launch cutoff `g`, roles have years `g`, `g+50`, `g+100`. `debris_ge_0.001_m`, `debris_ge_0.01_m`, and `debris_ge_0.1_m` are ≥1 mm, ≥1 cm and ≥10 cm fragment counts. Active and derelict counts are separate.

Columns ending `_cumulative` are sums of interval event counts or signed population changes from the initial record through that snapshot. A late-window total is **final cumulative minus late-start cumulative**; do not sum the three snapshots. Cumulative extraction was performed before selecting the three times. Exact time boundaries are present in the saved runs.

`catastrophic_intact_cumulative` counts catastrophic active–active, active–derelict, active–debris, derelict–derelict, and derelict–debris events. It excludes debris–debris events. It counts **events**, not the number of spacecraft lost. The extraction checks this field against the sum of its five categories.

`fragmentation_ge_*_m_cumulative` is a **net** fragment count change: births minus participant removal and other fragmentation bookkeeping. `atmosphere_ge_*_m_cumulative` is signed net change; global transfers between shells cancel, leaving atmospheric removal. `sourcesink_ge_*_m_cumulative` tracks any direct source/sink debris change; the selected late-window differences are all zero.

`source_directory` and `source_csv` are provenance paths relative to the original repository; regeneration from frozen inputs does not need them. They may not exist after moving the pack. All numerical endpoints are integer counts. The baseline cap is a maximum adaptive step, not a claim that every step has that duration.

## Recalculated outputs

| File in `data/` | Rows | Meaning |
| --- | ---: | --- |
| `baseline_per_run.csv` | 60 | Per-seed cutoff/final counts, ratios, late rates, event counts and process budgets |
| `baseline_condition_statistics.csv` | 18 | Six conditions × three size thresholds |
| `growth_factor_statistics.csv` | 12 | The two thresholds used in the paper figure |
| `numerical_summary.csv` | 6 | Three caps × two thresholds: mean, median, minimum and maximum |
| `native_comparison_calculated.csv` | 6 | Recomputed mean inactive counts and mean/native ratios |
| `expected_launches.csv` | 2 | Integrated scenario launch rates, not actual Poisson counts |

In per-run data, `_growth_factor = final/cutoff`; `_growing_century` means strictly `final > cutoff`; `_growing_late` means strictly `final > late_start`. Booleans use unrounded integers. `_late_net_per_year = (final-late_start)/50`. `_late_fragmentation_net`, `_late_atmosphere_net`, and `_late_sourcesink_net` are **50-year totals**, not rates. `_late_budget_residual` is the observed count change minus their sum and is exactly zero for every selected run and threshold.

Condition summaries report the median and linearly interpolated 10th/90th sample percentiles of **per-run ratios**. They do not report a ratio of mean populations. `late_net_mean_per_year` is an ensemble mean; `late_catastrophic_intact_median_per_year` is an ensemble median. `growing_century` and `growing_late` are counts out of `n=10`. Percentile bands describe realization spread and are not confidence intervals. The three-seed numerical summary reports the full range, not a comparable ten-seed percentile band.

Inactive population for the native comparison is **derelicts + all debris ≥1 mm**, excluding active satellites. `mean_over_native` divides the ten-seed arithmetic mean of that quantity by the native endpoint. It does not use the stochastic median. `fresh_reference_reproduced` identifies the one freshly rerun native condition; it does not indicate matching physical assumptions.

`tables/main_results_table.csv` contains unrounded statistics for ≥10 cm debris, including extra columns that support the figure and text. The `.tex` version displays only launch duration, PMD, late mean net rate and late median catastrophic-event rate. Wider sensitivity screens remain in `../final_analysis_20261221/` and are intentionally outside this short-paper selection.
