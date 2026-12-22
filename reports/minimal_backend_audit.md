# Minimal-change backend experiment

This is a deliberately separate candidate, not a replacement of the existing
report backend. Start point: `93431fd25b6af9c860749bb1cf67311c9919275e`
(`panic_optimization`). The original `collision_opt_2` and
`fragmentation_opt_3` are preserved unchanged in `tools.test_tools`.
The current production acceleration is also unchanged so the comparison has
a fixed baseline and previous report runs remain reproducible.

## Design

- `collision/minimal.py` is copied from `collision_opt_2`; its geometry,
  avoidance, pair construction and original Python SSA are retained. The step
  dispatches to `collision/sampling.py` for compiled grouped SSA or tau leaping.
  The helper obtains all coefficients from the original methods. Full A/M bins
  are needed for the mass-dependent survival policy and leap exposure guard.
- `fragmentation/minimal.py` is copied from `fragmentation_opt_3`. Its step,
  pair loop, catastrophic threshold, removal, cratering, satellite disabling,
  state mutation and diagnostics are retained. The only physical-path edit
  is passing whether a pair involves an active satellite to the cloud sampler.
  `fragmentation/breakup_sampling.py` replaces only the numerical sampling
  of the clouds. The Python sampler remains selectable.
- The same production Numba kernels, calibration and CDF code are imported
  instead of copying them. The candidate omits the duplicated compiled
  `common_fragmentation` state machine and adaptive threading/scheduling.
  CDF tables are disabled for individual clouds unless explicitly selected.
  Bulk calibration still uses the existing response/CDF implementation.
- The source/sink, controller, vectorized drag, recorder and physical inputs
  are unchanged. The minimal core configuration inherits the production
  integration controls: 62,500 s timestep cap, inactive absolute collision
  cap, 0.005 expected exposure, 32 expected collision events, 128 breakups,
  10 kg bulk reference-mass limit, 64 response nodes/doubling, 32,768
  calibration samples and calibration seed 731.

The candidate intentionally changes RNG draw order, uses one fragmentation
stream instead of shell streams, and skips bulk active hits. An exact seeded
trajectory comparison is not expected across numerical paths. Bulk largest
single breakup is unobserved. The mass cap, residual rounding, A/M and size
laws, and collision-energy classification remain the same as the original.
The bulk eligibility excludes the upper mass endpoint and zero expected cloud
weights to avoid interpolation outside the grid and to respect the individual
sampler's empty-cloud behavior. The original pair loop (including processing
order and mass feedback between batches) is the authority, rather than the
duplicated compiled state machine. This is not empirical validation.

## Is tau leaping necessary?

Retain it for the report workload until proven otherwise. Collision SSA has
at least O(number of events) cost, while eligible Poisson channels cost roughly
O(number of populated channels) per step. The older matched high-activity
benchmark in `acceleration.md` found 12.56x for the **combined** bulk path
versus individual processing; it does not isolate tau leaping. The newer
constant-launch 200-year run had zero bulk events and cannot justify dropping
tau leaping from the actual 50+100-year linear-launch scenario. The presentation
reports billions of inactive objects in the high-growth case. The first
simplification is therefore removal of redundant bookkeeping, not removal of
tau leaping. A matched late-state test of `production_no_tau` isolates the
effect of that decision with bulk fragmentation and survival policy retained.

## Measurements and acceptance

Use the original production config as the baseline, not the old default
controller's tiny collision-count target. Keep a common timestep and inventory
for each trial; compare matched warm throughput, total collision counts,
size-resolved populations, tracked masses and skipped events. Initial
compilation/response calibration are separately timed. Random draw order is
not a physical discrepancy. A fixed-duration matched late-state test is a
screen, not a substitute for independent full 30+100/50+100-year ensembles.

```sh
uv run --locked pytest -q tests/test_minimal_backend.py
uv run --locked python scripts/ablate_minimal_backend.py --steps 100 \
  --variants production original compiled_collision compiled_both tau_only minimal minimal_cdf \
  --output results/benchmarks/minimal_initial.json
uv run --locked python scripts/ablate_minimal_backend.py --growth-years 50 --steps 100 \
  --variants production production_serial production_no_tau production_no_bulk tau_only minimal minimal_cdf \
  --output results/benchmarks/minimal_growth50.json
uv run --locked python scripts/ablate_minimal_backend.py --checkpoint PATH_TO_TRUSTED_LATE_STATE.pkl \
  --variants production production_no_tau production_no_bulk minimal minimal_cdf \
  --output results/benchmarks/minimal_late.json
```

The `--scale` option gives an explicitly synthetic debris stress test; it is
not a historical or forecast scenario. For the full experiment, the target is
at least 0.5 of production throughput (no more than twice its runtime), while
retaining the relevant distributions within Monte Carlo and numerical
uncertainty. Do not make the candidate the production default until this gate
is satisfied on representative report states. This commit contains the
implementation and runnable test/ablation harness; no measured new timings
or passing test status are claimed here.
