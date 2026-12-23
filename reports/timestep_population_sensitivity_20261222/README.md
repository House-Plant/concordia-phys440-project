# Timestep sensitivity of debris populations

The main figure uses complete 150-year trajectories: 50 years of linear launches, then 100 years without launches, with 90% PMD. Only individual collision sampling and individual breakup clouds are included. The same eight seed identifiers are used at both caps; shared seeds do not imply identical physical event histories. The extra eight coarse-cap realizations are omitted to keep the comparison balanced.

| Maximum timestep (s) | ≥1 mm (billions) | ≥1 cm (millions) | ≥10 cm (thousands) |
|---|---|---|---|
| 62,500 | 7.05 [3.86, 11.55] | 32.71 [27.25, 38.00] | 239.71 [215.85, 264.34] |
| 15,625 | 20.72 [9.84, 32.84] | 32.67 [25.92, 39.33] | 249.40 [219.71, 274.51] |

Entries are arithmetic means [95% percentile-bootstrap confidence intervals]; n=8 per cap, 20,000 resamples. Intervals quantify mean-estimation uncertainty, not the range of individual outcomes or uncertainty in physical inputs.

## Interpretation

The mean ≥1 mm final population increases from 7.05 to 20.72 billion when the cap decreases from 62,500 to 15,625 seconds. This demonstrates substantial timestep sensitivity in these ensembles, not convergence. The ≥1 cm and ≥10 cm mean populations change much less, but their uncertainty also prevents a claim of convergence. Only two caps were tested over the full horizon, so neither an asymptote nor a convergence order can be estimated reliably.

The optional short-window figure uses four caps and 128 continuations per setting. Net debris changes are shown instead of final counts so that the large shared starting inventory cannot hide timestep effects. These are approximately 0.198-year continuations from fixed populations and must not be combined with the 150-year endpoints or presented as full-horizon convergence.

## Files

- `timestep_sensitivity.tex`: main PNG figure and caption; copy `source/` beside main.tex.
- `timestep_sensitivity_table.tex`: alternative table; requires booktabs.
- `short_window_refinement.tex`: optional four-cap diagnostic figure.
- `data/`: raw endpoint extracts and plotted summaries.
- `make_figures.py`: reproducible saved-output plotting; no new simulations.

These plots use one consistent numerical implementation. Older timestep plots from a different backend are not pooled with these results.
