# PHYS440 orbital-debris simulation

A small runnable project based directly on `collision_opt_2.py` and
`fragmentation_opt_3.py` from commit `cbd33e9`. The original SSA collision loop,
participant reservation, fragmentation pair loop, Python fragment-cloud draws,
physical laws and mass correction are the active implementation.

Each physics module contains its own sampling code. There are no replacement
sampling modules, shared compiled kernels, CDF tables, bulk breakup responses,
or alternate backends. Plotting, analysis and report code are excluded.

## Local optimizations

- Compile the existing collision-rate formula with `@njit(cache=True)` in the
  collision module. This compiles that same formula; it does not replace SSA.
- Reuse collision cumulative-sum arrays instead of allocating them every event.
- Use scalar state getters and proportional single-cell debris removal.
- Add the final fragment histogram through the existing vectorized state method.
- Cache fixed remnant geometry and sorted representative masses.
- Reuse cloud masses already calculated by the original conservation routine.

No original methods are removed or redirected to another sampler. The collision
module has its original 12 methods; fragmentation has its original 31 methods.
The original full-step reservation rule is used: surviving participants are not
reused by the collision sampler within the step.

### Source retention

Comparison with the exact originals, excluding blank and comment-only lines:

| Module | Current code lines matching original | Original code lines retained |
|---|---:|---:|
| Collision | 89.7% | 93.8% |
| Fragmentation | 97.3% | 97.7% |

An ordered Python-token comparison, also excluding comments and whitespace,
finds 93.0% of current collision tokens and 98.5% of current fragmentation tokens
in the originals. No padding or hidden replacement implementation is used to
meet these percentages.

The source originals remain in Git history, so a direct comparison is available:

```sh
git diff cbd33e9:src/tools/reference/collision_opt_2.py HEAD:src/tools/collision/collision.py
git diff cbd33e9:src/tools/reference/fragmentation_opt_3.py HEAD:src/tools/fragmentation/fragmentation.py
```

## Mass accounting

The original `fragmentation_opt_3.py` already budgets actual removed parent
masses, applies heaviest-first cloud trimming and stochastic residual deposition,
and debits surviving targets for actual crater ejecta. That handling is retained.
The discrete cloud correction conserves mass in expectation, rather than forcing
every single catastrophic cloud to have exactly its parent's mass. Cratering
checks verify the realized ejecta debit and nonnegative tracked mass. The mass
ledger counts cratering in `mass_removed_kg`; it must not be subtracted twice.

## Run

Use Python 3.12 and uv:

```sh
uv sync --locked

# Short run through both phases.
uv run --locked python -m tools --launch-years 0.01 --no-launch-years 0.01 \
  --output results/smoke-new.csv

# Full scenario; change seed and output for additional realizations.
uv run --locked python -m tools --launch-years 50 --no-launch-years 100 \
  --pmd 0.9 --seed 42 --timestep 62500 --output results/seed42.csv
```

The installed `orbital-debris` command accepts the same arguments; use `--help`
for the options. Existing outputs are preserved, so choose another filename for
another run. Results contain a CSV and a `.metadata.json` with numerical settings,
completion status, actual timestep extrema and per-shell collision peaks.

CSV `collision_events` counts collisions over its saved interval `dt_s`, not
only the final integration step. The first record is the initial state. Output
is monthly by default; `--record-interval 0` records each step.

## Experimental settings

Physical inputs, controller and shared atmosphere/source modules are retained
from the parent checkout: 36 shells at 200–2000 km, five length bins beginning
at 1 mm, four area-to-mass bins, one-year age bins, 15-year planned mission
lifetime, and immediate removal on successful PMD.

The inherited core setting is **n = 10^12**, so the default 62,500-second cap
ordinarily determines the timestep. The initial step is 1,000 seconds and the
configured minimum is 10 seconds. Use `--collision-limit` to change n and
`--timestep` to change the cap. The rate-history window stays 625,000 seconds;
phase boundaries may require shorter final steps. Sampling individually does
not establish timestep convergence.

## Verification and timing

84 functional tests pass, including repeated cratering, disabling transfers,
actual eroded parent masses, and mass-ledger checks. Direct comparisons against
the originals also matched every population and mass array, collision tally and
non-timing fragmentation tally after 200 early-state steps, 14 year-100 steps,
and one dense year-150 step with matched seeds. Three short, matched-state
benchmark ensembles (three seeds each; no recording; warm-up excluded) measured
approximately **1.22–1.26 times the original throughput**, or about 18–21% less
CPU time. These modest gains replace the earlier, more invasive compiled-sampler
speedups. They are not full 150-year timing measurements.

## Files

```text
data/raw/                 SATCAT catalogue and ESA density profile
src/tools/run.py          command-line runner
src/tools/core/           controller, state, initialization and random streams
src/tools/data_import/    catalogue and joint-population importers
src/tools/collision/      original collision module with local optimizations
src/tools/fragmentation/  original fragmentation module with local optimizations
src/tools/atmosphere/     shared atmospheric shell transport
src/tools/sourcesink/     launch projections, aging and disposal
src/tools/recorder/       CSV interval totals and population snapshots
tests/                   functional physics and output checks
```

Each module has a `config/default_config.py`; source/sink also has the no-launch
configuration. SATCAT/ESA assumptions and provenance are in `data/raw/esa/README.md`.

```sh
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked pytest -q
```
