# Simulation acceleration: historical measurements

These measurements precede the default-model alignment documented in
[acceleration_assumptions.md](acceleration_assumptions.md). They used SATCAT-only
initialization, constant launches, the earlier retirement/disabling assumptions
and unmitigated collision coefficients. Today's `opt_config.py` inherits ESA
initialization and the new default physics instead. Old checkpoints and numbers
below retain the old scenario; the current scripts/configurations do not recreate
that experiment merely by using the same seed. Current runs are saved separately
under `results/benchmarks/model_sync_20261202/`.

## What caused the slowdown

The growing debris population increases the pair collision rate, approximately
quadratically for a fixed population mixture. The original collision target of
10 events per shell makes the controller shorten timesteps as that rate grows.
Increasing that target reduces step overhead, but the Python collision SSA and
mass-corrected breakup sampler still visit individual events. That work grows
with the physical cascade. The original atmosphere implementation and writing
every timestep also become expensive when timesteps collapse.

In a fresh control using the then-current `opt_config` initial catalogue and
constant launch scenario, the Python implementation reached year 60.93 in 60 s.
The compiled individual-event implementation reached year 95.12 in 180 s with
the original collision-count timestep policy. Neither measurement is a timing
of a completed reference 200-year run.

## Changes and physical scope

The acceleration code is isolated under `src/tools/acceleration/`. The original
`collision_opt.py` and `fragmentation_opt_3.py` remain available as references.

Changes that retain the individual-event statistical model:

- Compile collision SSA and breakup generation with Numba, without `fastmath`.
- Update only collision propensities adjacent to changed inventories; group
  area-to-mass cells with identical collision radii before choosing participants.
- Use conditional binomial sampling and cached exact binomial CDFs for small
  multinomials. Cache the unit-mass power law, rather than floating mass keys.
- Keep common debris bookkeeping in compiled array loops; retain the original
  age selection for satellite removal. Batch shells or use independent shell
  random streams in threads according to the amount of individual-event work.
- Vectorize atmospheric transfers with the original probabilities and draws.
- Record approximately monthly snapshots, accumulating every collision over the
  interval. Flush the final partial interval and retain full restart checkpoints.

The under-ten-minute mode also changes numerical integration:

- Abundant non-active collision channels use Poisson tau leaps. Summed expected
  inventory depletion and crater-mass exposure must stay below 0.5% of each
  affected pool. Critical channels use SSA; infeasible leaps fall back to SSA.
  Individually sampled channels retain their actual SSA first-arrival order.
- Surviving noncatastrophic debris/derelict targets remain available for further
  impacts within the step. The original mode reserved both participants for the
  entire step, even when fragmentation retained the target. Active satellites
  retain the original conservative reservation policy.
- Batches of at least 128 breakups with reference mass at most 10 kg use calibrated
  response moments of the original mass-corrected sampler. Larger breakups,
  low-multiplicity channels and active hits retain individual sampling.
- The response grid has 64 nodes per mass doubling and 32,768 calibration samples
  per node. Residual deposition is integrated analytically; bounded mixture
  importance sampling resolves rare pre-correction area-to-mass outcomes.
  Interpolation is linear in mass for means and covariances. Expected mass is
  checked at every calibration node and preserved between nodes.
- Well-populated outputs use correlated Gaussian fluctuations. Rare outputs use
  nonnegative integer laws matching their calibrated mean and variance, including
  bursts. Cross-correlations involving these rare outputs and higher moments are
  approximated. These approximations require convergence checks for a different
  research scenario; they are not bit-identical replacements for event sampling.
- The outer timestep is capped at 62,500 s (17.4 hours), rather than being limited
  by an arbitrary small event count. Earlier frozen-state checks rejected the
  much coarser 1,000,000 s cap; 62,500 s agreed with the finer reference within
  the sampled stochastic uncertainty.

No fragment size bins or collision categories were removed. NASA breakup-law
parameters, the catastrophic threshold, area-to-mass model, mass correction,
launches, retirement and atmospheric parameters were not tuned for speed.
Concurrent catalogue and launch-projection work is separate from this change.
At measurement time `opt_config.py` retained its SATCAT initial interpreter;
the ESA initialization was a different experiment and is not the timed case here.
Both configurations now share the default physical inputs; see the audit above.

## Measurements

Machine: Apple M2, 8 CPU cores, 8 GiB memory. Python 3.12, project `uv.lock`.

| Matched experiment | Reference | Accelerated | Speedup |
| --- | ---: | ---: | ---: |
| Accepted year-200 state, 500 one-second steps, median of 3 warmed trials, individual events and original reservation policy | 3.5436 s Python | 0.1901 s compiled | 18.64× |
| Frozen year-152.99 state, eight independent 0.1-year continuations, same timestep/reservation settings | 60.4659 s compiled individual | 4.8142 s bulk | 12.56× |

The first comparison processed 89,350 versus 89,121 collisions: stochastic draw
order differs, so the trajectories are not seed-identical. The second comparison
does not include rebuilding the response cache. Speedups concern these workloads;
they must not be multiplied to claim a full-run speedup.

The accepted seed-42 run completed **200 years in 252.407 s (4 min 12 s)**,
including rebuilding the response cache, monthly CSV output, ten-second restart
checkpoints and population/mass validity checks after all 100,986 timesteps.
The first step, including response calibration, took 66.868 s. Numba's disk
compilation cache was already available; this is a cold response-cache timing,
not a measurement of installing dependencies and compiling everything on a new
machine. It processed 125,162,916,168 collision events, mostly in aggregate.
Final populations were 752 active satellites, 78,870 derelicts and
452,703,207,569 debris objects. This timing applies to `opt_config.py`, SATCAT
initialization, seed 42 and the then-current constant launch scenario.

The accepted timing and final state are recorded in
`results/benchmarks/acceleration_summary.json` and the full monthly output in
`results/benchmarks/complete200_accepted.csv`.

## Numerical checks

The dense frozen-state comparison starts with 145.17 billion objects in the
smallest length bin. It uses seeds 9000–9007 and compares individual-event and
bulk processing from exactly the same state. Collision means differ by 0.00059%;
smallest-bin net growth differs by 0.568%, or 1.10 combined standard errors.
Final debris mass differs by 0.0178%, or 0.88 combined standard errors. All
compared nonconstant observables are within 1.2 combined standard errors.
This is a local stochastic accuracy check, not an exact 200-year trajectory
comparison. The report JSON retains means, standard errors and initial counts.

A second eight-seed comparison uses the accepted run's own year-146.03
checkpoint, with 68.45 billion debris objects and the current launch scenario.
Smallest-bin net growth differs by 0.502% (0.26 combined standard errors), and
debris mass by 0.00192% (0.03 combined standard errors). All compared nonconstant
observables are within 1.4 combined standard errors. Eight trials do not tightly
constrain rare-event tails or long-term accumulated numerical error.

Automated checks cover original mass-correction draws, atmospheric count/mass
transfers, collision depletion and channel ordering, bookkeeping with and without
mass correction, individual breakup sample means, residual rare-fragment
probabilities, importance-weighted moments, rare burst variance, covariance
interpolation, thread/batch stream equivalence and recorded collision totals.
The full suite passed **83 tests**. Acceleration code and its scripts pass Ruff
checks and formatting; `uv lock --check` passes. The final CSV has 2,349 snapshots
(84,564 shell rows), reaches exactly year 200 and contains all 125,162,916,168
collision events. Final CSV populations match the reloaded checkpoint, the
recorder has no pending events, and the original `results/simulation.csv` remains
303,579,902 bytes. Validation now discards the recorder restored from a checkpoint;
a regression test prevents trial trajectories from appending to research output.

## Reproduction

The commands below now run the current default-aligned experiment. Reproducing
the historical numbers additionally requires its archived physical configuration
and implementation, not a current-config run. From the repository root:

```sh
uv run --locked python scripts/benchmark_simulation.py --years 200 --seed 42 --check-every-step --checkpoint results/benchmarks/year200.pkl --record results/benchmarks/year200.csv
uv run --locked python scripts/compare_simulation_backends.py results/benchmarks/complete200_accepted.pkl
uv run --locked python scripts/validate_acceleration.py results/benchmarks/cdf_200.pkl --years 0.1 --seeds 8
uv run --locked pytest -q
```

The benchmark defaults to `src/tools/core/config/opt_config.py`. First use builds
the response cache under `results/benchmarks/response_*.npz`; later runs reuse it.
For individually sampled reference integration, pass
`--config src/tools/acceleration/exact_config.py`. Seed reproducibility applies
within a mode; random draw order differs between modes. Load only trusted pickle
checkpoints. Generated benchmark files are ignored by Git.
