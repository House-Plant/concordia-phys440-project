# Testing whether collision tau leaping preserves ensemble averages

This study addresses the paper's intended claim: collision tau leaping provides computational savings while retaining sufficiently similar ensemble means to the non-leaping implementation. It is designed to measure that claim; an imprecise or materially different result remains a result. It is not a comparison of production bookkeeping against the original pair loop.

## Reference and the two errors

The public `individual_config.py` and `tau_config.py` are the primary pair. They share physical inputs, target-survival policy, original-based collision/fragmentation modules, compiled individual mass-corrected breakup clouds, CDF sampling, atmospheric transport, source/sink implementation and controller policy. Neither uses aggregate breakup responses or shell threading. Only the collision sampling policy changes. Original source files are not edited; overrides and recording are study-local.

For an observable f and a common starting condition/horizon, separate

    mean(tau, h, epsilon) - mean(SSA, h/8)
      = [mean(tau, h, epsilon) - mean(SSA, h)]
      + [mean(SSA, h) - mean(SSA, h/8)].

The first term measures the tau contribution at a fixed outer step. The second measures outer-step sensitivity with tau removed. The finest non-leaping result is a numerical reference, not established physical truth. Source, fragmentation and atmospheric updates remain split at finite steps, even with conditional SSA collisions.

Rathinam et al. establish consistency and convergence results for specified tau-leaping schemes under their assumptions; those orders cannot simply be assigned to this code. Cao, Gillespie and Petzold select tau by controlling propensity changes. Our code instead applies frozen-rate leaps across the outer step, with an expected-exposure guard and SSA fallback. Epsilon here changes channel eligibility, rather than independently selecting a nested leap duration. [Rathinam et al. (2005)](https://doi.org/10.1137/040603206), [Cao et al. (2006)](https://doi.org/10.1063/1.2159468).

## Fixed design before the main ensembles

1. **Conditional, matched-checkpoint grid:** start from the saved year-100 and year-150 states of the audited 50+100-year, 90% PMD, seed-42 production trajectory. These contain approximately 2.72 and 23.35 billion fragments >=1 mm. The checkpoint selects a common initial population, rather than defining the law used to continue it. Continue with the individual/tau pair for 6,250,000 seconds (about 0.198 years), with fresh independent seeds 10000–10127. Use 128 realizations per cell.
2. **Outer cap grid:** 62,500, 31,250, 15,625 and 7,812.5 seconds, for both non-leaping and default-epsilon tau modes. The actual controller selects the step; its ordinary initial 1,000-second step and final clipping are retained and recorded.
3. **Tau guard grid:** at caps 62,500 and 15,625 seconds, add epsilon = 0.0025, 0.00005 and 0.0000005 to the default 0.005, with the same 128-seed ensemble and fixed minimum of 32 expected collision events. The broad range is intentional: a modest epsilon change can leave every eligibility decision unchanged. Actual leaped-event counts are recorded so an ineffective refinement cannot be mistaken for evidence of accuracy.
4. **End-to-end comparison:** run the complete 50 launch years plus 100 no-launch years with both public modes. At the default cap use 16 fresh seeds (20000–20015) per mode. At the quarter cap use eight (20000–20007) per mode. This is 48 full trajectories. Preserve exact boundaries at years 50, 100 and 150. These test whether local agreement survives long-term feedback and whether the non-leaping full-horizon result remains cap-sensitive. They do not constitute a full four-level long-horizon convergence proof.

The conditional grid has 28 cells and 3,584 continuations. The complete-trajectory grid has 48 runs. Timing pilots use disjoint seeds 9000/9001 and do not increase these ensemble sizes. Earlier three-seed fully optimized runs and the extra production pilots are retained as preliminary screens, not pooled with the public individual/tau means.

The step cap, epsilon ladder, seed sets, sample sizes and error bands are fixed before the main cells run. There is no stopping when a favourable interval first appears. If later precision work is needed, it must be identified as a separate experiment. An incomplete trajectory is retained and excluded, not silently treated as an endpoint.

## Observables and an agreement criterion

Primary observables are final fragment populations >=1 mm and >=10 cm, using arithmetic ensemble means. >=1 cm, net population increments, catastrophic intact-object event rates, variance ratios and distribution distances are secondary diagnostics. Growth factors and late 50-year budgets are also retained for complete trajectories.

The working practical-equivalence band is **±5% for the ratio of arithmetic population means**, with ±10% shown as a prespecified sensitivity band. These are project engineering criteria, not thresholds supplied by the tau literature. The default-cap/default-epsilon pair is the primary claim. Both primary size thresholds must satisfy the criterion for a joint statement. Other h/epsilon contrasts diagnose convergence and identify the scope of any supported claim.

Report the estimate mean(tau)/mean(individual)-1, a paired bootstrap confidence interval, and the underlying means, standard deviations, sample sizes and raw endpoints. Pairing resamples independent seed blocks, preserving observed dependence between two implementations driven from each seed. A shared seed is not a verified shared-Poisson coupling or the same physical trajectory; no strong/pathwise convergence claim follows. Anderson and Higham use explicit couplings for variance reduction, which this study does not implement. [Anderson & Higham (2012)](https://doi.org/10.1137/110840546).

Use the equivalence-test logic of bounds chosen in advance. A nonsignificant difference or overlap between population-spread bars does not establish equivalence. Standard TOST uses two one-sided tests, or a corresponding 90% interval; we additionally report 95% bootstrap intervals as a more conservative descriptive check. Normal-approximation tests on the paired linear contrasts T-(1-delta)I and T-(1+delta)I are diagnostics, with particular caution for the small, skewed complete-trajectory ensembles. Uncertainty that extends outside the band means the desired precision has not been established. [Lakens (2017)](https://doi.org/10.1177/1948550617697177).

The fixed-checkpoint initial inventory is large, so a small endpoint-relative difference could conceal a substantial difference in the much smaller increment. Also report the mean increment difference divided by the non-leaping ensemble's mean absolute increment. A ±10% band on that secondary scale flags disagreements hidden by the common baseline; do not describe a local drift as preserved merely because the initial inventory dominates both endpoints. Retain the signed mean increments and their uncertainty, particularly where the net drift is near zero.

Cao and Petzold distinguish approximation error from the finite-sample distance between two Monte Carlo representations of the same distribution. Accordingly, show mean-estimation intervals separately from realization spread, retain distribution diagnostics, and do not infer numerical bias from a single divergent seeded path. [Cao & Petzold (2006)](https://doi.org/10.1016/j.jcp.2005.06.012).

## Checks and scope

- Confirm equal physical/configuration values and individual breakup treatment in the paired modes. Record actual cap, epsilon, step counts, leaped collisions and zero bulk breakup responses.
- Check nonnegative counts, finite/nonnegative masses, scheduled-versus-processed event accounting, population budgets and unchanged source/input hashes. The existing full-run interval-budget recorder is reused.
- Estimate outer-step differences against the finest non-leaping result. Fit no convergence order when differences are below Monte Carlo resolution or change sign within their uncertainty. Shared shell/age/length discretizations remain fixed; this is not a spatial-grid validation.
- Report exact runtime/workload definitions. Conditional timings share a starting population and duration. End-to-end speed comparisons also depend on any divergence in the workload and cannot prove equal accuracy.
- Scope any paper statement to the tested conditions, horizons, observables and margin. The conditional continuations are not 150-year trajectories, and the full 90% PMD experiment does not validate every launch/PMD combination.

All plots are PNGs. Scripts, plans, source hashes, raw outputs, arithmetic and captions are saved separately from the existing report and machinery.
