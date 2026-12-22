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

## First measured screen (2026-12-21, GitHub Actions Linux)

[Run 50939362926](https://github.com/House-Plant/concordia-phys440-project/actions/runs/50939362926),
commit `e0fd3fe52637ce8360320c8c66325a4e1f97f5fa`. All six new tests
passed. Each timing covered 100 fixed 62,500-second steps, seed 42,
with a disposable warm-up step and no CSV output.

| Variant | Initial | Synthetic 50x debris | Actual linear-growth year 50 |
| --- | ---: | ---: | ---: |
| Production | 100% | 100% | 100% |
| Compiled collision only | 162% | — | — |
| Compiled collision and cloud sampling | 175% | — | — |
| Tau plus compiled individual cloud sampling | 107% | 29% | 77% |
| Minimal, bulk enabled | 106% | 28% | 72% |
| Minimal with individual CDF tables | 107% | 31% | 81% |
| Production without tau | — | 115% | 124% |
| Production without bulk clouds | — | 97% | 100% |
| Production without threading | — | 100% | 105% |

No bulk collision or breakup batches activated in any of these snapshots.
Thus these data do not establish that tau leaping or bulk clouds are unnecessary
in a developed cascade. The 50x synthetic state had 2.60 billion initial
debris, but only about 26,000 total collisions over the 100 steps. The
minimal candidate failed the 50% throughput target there. The measured
bottleneck was fragmentation (0.402 s vs production 0.076 s); collision
timing differed by only 0.003 s. CDFs did not repair the overhead.

Next addition: scalar state accessors and proportional single-cell
debris removal, plus vectorized histogram addition, are kept inside
SimulationState. The original pair loop and its classification, mass and
disabling rules remain unchanged. Repeated small allocation of sampling
buffers is removed. Both changes retain the original physics and are
tested against the candidate's previous code with identical draws.

The benchmark now includes a distinct reservation policy comparison,
explicit no-launch continuation to the actual year-150 state, and
size-resolved end counts. First-screen results are preserved in
`minimal_backend_measurements_round1.json`. The original first-screen
compiled collision variants allowed surviving-target reuse, so their
speed comparisons are not pure same-policy ablations. The revised
compiled-only variants reserve both objects until reuse is separately
enabled. The recorded first-screen numbers are not overwritten.

## Second measured screen

[Run 50940144721](https://github.com/House-Plant/concordia-phys440-project/actions/runs/50940144721),
commit `ddadd02f8f5b01f3038e0f98a5d32b3f4700df57`. Sixteen tests passed.
The 50x workload uses 500 timesteps and three seeds; 500x and actual late
snapshots use 100 timesteps and one seed. Relative throughput:

| Variant | 50x synthetic | 500x synthetic | Actual year 150 |
| --- | ---: | ---: | ---: |
| Production | 100% | 100% | 100% |
| Production, serial | 103% | 121% | 115% |
| Production, no tau | 115% | 83% | 33% |
| Production, no bulk clouds | 99% | 87% | 17% |
| Minimal, no scalar operations | 27% | 30% | 21% |
| Minimal + scalar state | 47% | 46% | 35% |
| Minimal + scalar state + CDF | 48% | 52% | 38% |

Actual year-150 state: 20,815,713,842 initial debris; 4,533,747 scheduled
collisions over 100 steps, 4,474,295 leaped, 4,359,960 bulk breakups.
Removing tau increases collision time from 0.0577 s to 0.4535 s and
total runtime from 0.1925 s to 0.5885 s. Removing bulk clouds increases
fragmentation time from 0.1067 s to 1.0528 s and total runtime to 1.1443 s.
These are decisive reasons to retain both methods for the actual report
scenario. CDF and scalar state operations preserve the original pair
loop; the candidate with CDF matches the serial production trajectory
in these three matched-state tests to the reported integer inventories.
This does not yet establish full-run equivalence.

The second candidate still fails the half-speed requirement on year 150.
The next small change reuses participant counts within each pair rather
than retrieving them three times; caches static cap data and parent
index; and avoids allocating an expected-count vector for bulk clouds.
The physics and order of pair processing are unchanged. A cheap
length-group upper-bound check selects grouped SSA when no full A/M
channel can reach the leap threshold (same conditional event law,
different RNG draw order). This specifically targets the non-leaping
overhead seen at initialization and the 50x stress state.
Raw measurements: `minimal_backend_measurements_round2.json`.

## Source preservation and remaining numerical assumptions

Direct ordered-line comparison after the third implementation pass (excluding
final blank lines): collision has 173/173 original lines retained (179 total);
fragmentation has 1,125/1,139 original lines retained (1,198 total). The
collision change is an import plus a dispatch in step; the remaining methods
are identical. Fragmentation retains 22 original methods verbatim, including
step, crater_target, the physical breakup equations, A/M model, original
cloud mass correction, and disabling probability. Its pair handler uses the
same classification and state updates, with a scalar-count cache and sampling
dispatch. This comparison excludes the separate helpers.

The candidate inherits the production controller's 62,500-second cap and
inactive absolute collision-count target; those differ from the earlier
handmade default. Surviving inactive targets can still be hit more than once
within a stage, based on frozen pooled mean masses, unlike original full
reservation. The 0.005 exposure bound is an expected local inventory/mass
bound, not a trajectory error guarantee. The low-activity grouped-SSA
selection does not change that survivor policy. It is justified only while
radius and avoidance are identical for all A/M bins of one length group.

Bulk breakups reuse the calibrated moment closure, not a new NASA physical
law; rare marginal correlations and higher moments are approximated.
The production physical assumptions and references remain documented in
`acceleration_assumptions.md`. The candidate never substitutes an aggregate
response for an active-satellite impact. Response sampling is conditioned on
the same batch reference mass/parent cap and requires mass budget equal to
reference mass within the existing numerical tolerance. The original
mass-corrected individual sampler remains the fallback.

The CDF sampler uses conditional binomial draws and inverse CDF tables:
it preserves the law within finite floating/uniform precision. The candidate
uses one persistent fragmentation RNG stream rather than adaptive shell
threading. A same-seed difference from threaded production or from the
low-rate SSA dispatch is therefore expected; compare ensembles and
convergence, not just an individual path. Vectorized atmosphere, source/sink
and recorder are unchanged. Full-run timing excludes CSV recording in both
backends; this isolates evolution costs and does not measure total report
pipeline wall time.

The third benchmark run is [50941341453](https://github.com/House-Plant/concordia-phys440-project/actions/runs/50941341453).
The regression job reports 18 tests passed. The matched-state and full-run
timing acceptance checks are separate from those regressions.

## Third measured screen and public comparison modes

[Run 50941341453](https://github.com/House-Plant/concordia-phys440-project/actions/runs/50941341453)
completed successfully, including 18 regression/state tests.
The latest adaptive minimal candidate (tau plus bulk, original pair loop)
achieved 56.0% of production throughput in the 50x stress screen and 39.6%
at the matched year-150 state. The full-run single-seed timing was 91.85 s
versus 82.25 s (89.5% throughput), but final debris inventories were 5.75
billion versus 20.82 billion and no-launch collision totals were 46.59 million
versus 426.51 million. These are not matched computational workloads or
evidence of equivalent forecast accuracy. The production no-tau slowdown
of 3.06x was measured over 100 steps at year 150, not an upper bound or a
full-run no-tau timing.

Three public configs now provide a nested numerical comparison:
individual = grouped SSA and individual cloud sampling; tau = exactly
individual plus guarded collision tau leaping; full = unchanged production.
Individual and tau deliberately share the production timestep and
surviving-target policy, so disabling tau does not simultaneously change
the reservation policy. Both use exact-law compiled CDF sampling, serial
original pair bookkeeping and vectorized atmospheric transport. Neither
uses aggregate cloud responses. These remain split-stage histogram
simulations; timestep refinement and independent ensembles are necessary
for numerical-accuracy claims. The older default and exact_config preserve
original full reservation for separate tests. The existing minimal_config
is retained as an experimental tau-plus-bulk candidate, not a public tier.

## Repository consolidation

The paths above describe the historical benchmark commits. In the cleaned
layout the original-based modules are `collision/collision.py` and
`fragmentation/fragmentation.py`; full versions are `full.py` in each physics
directory. All historical handmade source files live in `tools/reference`;
the original production inheritance links are preserved there. The compiled
kernels are shared in `core/compiled_kernels.py`, and fragmentation owns its
tables and calibration. The three public modes import the common
`core/config/physical.py`. Historical global configs and the experimental
tau-plus-bulk path live in `reference/config`. The old package and duplicate
active config files are deleted; controller() now selects full by default.
No physical inputs or sampling algorithms were changed in this move.
The old import paths in serialized pickle checkpoints are not compatible;
reproduce those using the exact original commit. Numerical benchmarks above
remain associated with their original commit IDs.
