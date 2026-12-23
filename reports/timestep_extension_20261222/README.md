# Expanded timestep and collision-tau study

This study reads the existing optimized/full implementation without editing simulation modules, physical inputs, the existing report or the earlier experiment outputs. New run outputs are in `results/timestep_extension_20261222/`.

The primary comparison extends the 31,250 s and 15,625 s caps from three to ten realizations each (seeds 42–51), reusing the six existing smaller-cap runs and the ten archived/audited 62,500 s baselines. It requires **14 additional trajectories**. All cases use 50 years of linear payload launches, 90% PMD, and 100 years without launches, with exact boundaries at years 50, 100 and 150. The earlier six current-full baseline reproductions are not extra independent seeds.

A separate **six-run control** disables collision tau leaping at caps of 62,500 and 15,625 s, with seeds 42–44. It retains the full collision and fragmentation modules, grouped conditional collision SSA, surviving-target reuse, bulk breakup responses, compiled bookkeeping and shell threading. These three-seed controls are exploratory. They are compared with the matching three tau-enabled seeds, not with the ten-seed mean as if the sample sizes were equal.

The controls use `hybrid=False` only in a run-local collision configuration. This selects grouped conditional SSA in `tools.collision.full`; it does not select the public original-pair-loop individual backend or disable bulk fragmentation. Grouped SSA is a reference for the conditional collision stage, not an exact solution of the full continuous physical dynamics.

## Why the timestep cap also matters for tau

Full mode calls the guarded Poisson/SSA collision sampler with the actual outer step. At a fixed state, each channel's expected count is its rate times that step. A channel must be an inactive–inactive interaction with at least 32 expected events and must pass aggregate expected inventory/mass exposure guards (epsilon 0.005). Active-object channels use SSA.

Reducing the cap lowers the expected count, potentially moving a channel below the 32-event threshold. It also lowers expected exposure, potentially allowing a previously rejected channel through the guard. Eligibility can therefore change in either direction. The guard bounds expected local exposure; it does not bound realized Poisson fluctuations or error in the final population. The implementation separates frozen-rate leaped channels from SSA channels over the outer step, so their continuously evolving competition is approximated.

The outer step additionally determines the spacing of source, collision, fragmentation and atmospheric updates. Collision multiplicities per step can change whether bulk fragmentation responses are used. A full-backend timestep comparison therefore tests this complete numerical scheme. A scalar cap is not a switch that disables tau, and a smaller cap is not by itself proof of convergence.

The old epsilon-halving test (0.005 to 0.0025) reproduced all three default-cap endpoints exactly. That establishes insensitivity to that tested change on those paths; it does not show that tau error is zero. The explicit tau-disabled controls are a stronger diagnostic, although their small ensembles still cannot isolate all distributional differences from stochastic variation.

## Outputs and interpretation

`analyze_extension.py` verifies physical/configuration agreement, same-seed initial populations, exact observation boundaries, event-count accounting, late population budgets, mass ledgers, nonnegative saved states and unchanged machinery hashes. It supplies per-run endpoints, ensemble summaries, separate matched-cohort tau controls and a refreshed PNG. A post-run observation counter records actual leaped-event totals in later new workers; the first pilots and older archived runs lack that additional counter. Reading this counter makes no random draws.

The earlier figure used the full range of three realizations. The expanded figure uses individual points, medians and 10th–90th realization percentiles for ten seeds, consistent with the other paper figures. The supporting CSV also retains the full range. A narrower percentile bar than an earlier min–max bar is not evidence that uncertainty or stochastic variability decreased. Bootstrap intervals supplied in CSVs describe resampling uncertainty in sample means/medians and are exploratory for these small, skewed ensembles; they are distinct from the plotted realization percentiles.

Run orchestration is process-isolated, with two trajectories at once and a process-bound `caffeinate` assertion. Each trajectory has an explicit wall-time budget; failed or incomplete runs are retained and excluded, rather than silently shortened. Workers use the existing study-only startup shim to supply the missing NumPy name in the unchanged physical config.

```sh
.venv/bin/python reports/timestep_extension_20261222/run_extension.py --stage pilot
.venv/bin/python reports/timestep_extension_20261222/run_extension.py --stage all
.venv/bin/python reports/timestep_extension_20261222/analyze_extension.py
```

`--partial` permits an interim analysis without claiming a complete study. `--publish` updates the existing figure-input PNG, its caption and supporting CSVs after the complete study passes validation. The old three-seed plot is retained in this study's `previous/` directory. The original 20261221 study and earlier paper-results pack remain historical snapshots.
