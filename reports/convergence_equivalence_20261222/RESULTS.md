# Collision tau-leaping validation results

The complete planned experiment finished and passed saved-output/source checks. The default-cap, default-epsilon claim of joint mean-population equivalence within ±5% is **not established by the stated 95% interval criterion**. See the actual intervals below; a failure to establish this precision is not automatically evidence of a large bias.

## Complete 50+100-year trajectories

Both public modes use the original-based pair-processing modules and identical individual mass-corrected breakup sampling. No aggregate breakup responses are used. The default cap has 16 independent seed blocks per mode; the quarter cap has eight. Timing pilots are excluded. Differences are ratios of arithmetic means, rather than ratios of medians or means of logged counts.

| Cap (s) | Minimum size | n per mode | Mean difference | 95% interval | Within 5% | Within 10% |
| --- | --- | --- | --- | --- | --- | --- |
| 15,625 | 1 mm | 8 | -0.64% | [-4.49%, +2.40%] | True | True |
| 15,625 | 10 cm | 8 | +0.59% | [-1.95%, +3.61%] | True | True |
| 62,500 | 1 mm | 16 | +8.01% | [+2.20%, +13.69%] | False | False |
| 62,500 | 10 cm | 16 | +1.50% | [-1.00%, +4.37%] | True | True |

Both primary size thresholds must meet the prespecified band for a joint default-cap statement. Intervals spanning the band boundary are inconclusive at that precision. `tost_p_5pct` and `tost_p_10pct` are also retained as normal-approximation diagnostics, especially cautiously for these small, skewed full-horizon samples. The primary descriptive criterion here uses the conservative 95% bootstrap interval.

## Conditional continuation checks

Each cell has 128 continuations lasting 6,250,000 seconds (approximately 0.198 years), from an identical saved year-100 or year-150 population. These are conditional tests, not additional 150-year simulations.

| Starting year | Cap (s) | Size | Mean endpoint difference | 95% interval | Leaped collisions |
| --- | --- | --- | --- | --- | --- |
| 100 | 15,625 | 1 mm | +0.001% | [-0.020%, +0.022%] | 66.8% |
| 100 | 15,625 | 10 cm | -0.000% | [-0.079%, +0.079%] | 66.8% |
| 100 | 62,500 | 1 mm | +0.016% | [-0.010%, +0.042%] | 88.1% |
| 100 | 62,500 | 10 cm | +0.068% | [-0.031%, +0.168%] | 88.1% |
| 150 | 15,625 | 1 mm | -0.000% | [-0.003%, +0.002%] | 96.9% |
| 150 | 15,625 | 10 cm | -0.016% | [-0.083%, +0.051%] | 96.9% |
| 150 | 62,500 | 1 mm | +0.001% | [-0.002%, +0.004%] | 98.9% |
| 150 | 62,500 | 10 cm | +0.022% | [-0.046%, +0.091%] | 98.9% |

The full epsilon grid and four-level outer-step grid are in the CSVs. The epsilon guard is tested at 0.005, 0.0025, 0.00005 and 0.0000005 for two outer caps. Actual leaped-event fractions show whether a tighter guard changes the sampler. A halving that leaves every eligibility decision unchanged cannot establish tau accuracy by itself.

Check `scaled_increment_difference` and its interval alongside the endpoint difference. This normalizes the mean increment difference by the non-leaping ensemble's mean absolute increment; it exposes changes hidden by a large shared initial inventory. The secondary ±10% increment band is distinct from the primary ±5% endpoint band.

## Timestep convergence is separate

`nonleaping_step_comparisons.csv` compares each outer cap with 7,812.5 s in the conditional non-leaping ensembles. `full_nonleaping_step_comparisons.csv` compares the complete coarse and quarter-step trajectories on their eight common seeds. The finest sampled result is a reference, not proof of exact continuous dynamics. No convergence order is fitted through Monte Carlo noise.

## What to use in the paper

Use the complete-trajectory graph to address long-horizon mean agreement, and the conditional increment/step graphs to separate tau control from outer-step effects. Report the numerical difference, interval, ensemble size and tested scenario. A nonsignificant difference alone is insufficient to claim equivalence; do not turn an unresolved interval into a statement that the methods are the same. Mean agreement also does not establish agreement in every realization or tail probability.

This study isolates collision tau leaping. Bulk breakup response calibration, physical-input uncertainty, spatial/age-grid refinement and equivalence of the full production backend to the public tau backend are outside its scope. The simulation machinery and existing report remain unchanged.

See [PLAN.md](PLAN.md) for the literature-based design and all prespecified settings, [data/](data/) for raw extracts and statistics, [figures/](figures/) for PNGs, and [leaping_validation_figures.tex](leaping_validation_figures.tex) for captioned imports. All published plots use complete ensembles, and confidence intervals describe mean-estimation uncertainty rather than realization percentiles.
