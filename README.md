# PHYS440 orbital-debris simulation

This branch packages the original-based, non-leaping implementation we
previously developed. The collision and fragmentation modules retain their
original Python methods, physical formulas and fragmentation pair loop. Their
default execution uses the agreed compiled individual samplers, CDF tables,
scalar bookkeeping and cached participant counts. Atmospheric transport retains
the shared vectorized update. SATCAT/ESA importers, source/sink, state/controller,
CSV recorder and a basic runner are included.

The full production backend, collision leaping, aggregate breakup responses,
shell threading, plotting, analysis and report files are absent.

### Relationship to the originals

- `collision/collision.py` is the previously agreed original-based version of
  `collision_opt_2.py`: all original methods remain, plus the compiled dispatch.
- `fragmentation/fragmentation.py` is the previously agreed original-based
  version of `fragmentation_opt_3.py`. Its original cloud sampling and mass
  correction methods are retained, with a small fast dispatch at the start of
  the original sampling method.
  The original pair loop, cratering and physical laws remain in this module;
  scalar access and per-pair caching avoid repeated array allocations.
- `collision/sampling.py`, `fragmentation/breakup_sampling.py`, the CDF tables,
  and `core/compiled_kernels.py` contain only the required non-leaping helpers.
- The default `sampling = "compiled"` selects those helpers. The original
  Python samplers remain available in the same modules with `sampling = "python"`;
  there are no duplicate historical module files or separate public mode configs.

The source originals and the original-based implementation are preserved in
commit `cbd33e9` on the report branch, making these changes directly reviewable.

## Run

Use Python 3.12 and uv:

```sh
uv sync --locked

# Short check of initialization, both launch phases, and output.
uv run --locked python -m tools --launch-years 0.01 --no-launch-years 0.01 \
  --output results/smoke.csv

# Main scenario; change the seed/output for additional realizations.
uv run --locked python -m tools --launch-years 50 --no-launch-years 100 \
  --pmd 0.9 --seed 42 --timestep 62500 --output results/seed42.csv
```

The installed `orbital-debris` command accepts the same arguments. `--help`
lists the controls. Initial compilation takes longer than subsequent runs.
Existing output files are preserved; choose another filename for a new run.

Each run writes a CSV and a companion `.metadata.json` containing the numerical
settings, completion status, actual timestep extrema, and the maximum observed
collisions in one step for each shell. CSV `collision_events` counts events over
the saved interval `dt_s`, not just its last integration step. The first row for
each shell is the initial state, with zero elapsed time. Outputs are monthly by
default; `--record-interval 0` saves every step.

## Numerical settings

The physical inputs and individual-event model are inherited from the parent:
36 altitude shells from 200–2000 km, five length bins beginning at 1 mm,
four area-to-mass bins, one-year age bins, 15-year planned service lifetime,
and immediate removal on successful PMD. Noncatastrophic inactive targets may
be reused during the collision stage using its frozen mass classification.
The modules run in source/sink, collision, fragmentation, atmosphere order.

The inherited collision-count control is **n = 10^12**, so the default
62,500-second cap ordinarily determines the timestep. The configured minimum
is 10 seconds and the initial step is 1,000 seconds. Set `--collision-limit`
to choose another n and `--timestep` to refine the cap. The collision-rate
history window remains 625,000 seconds when the cap changes. Exact phase
boundaries can require steps shorter than the minimum. Individual collision
sampling does not remove timestep, histogram, or process-splitting errors.
No claim of timestep convergence is made.

## Files

```text
data/raw/                 SATCAT catalogue and ESA altitude-density profile
src/tools/run.py          command-line simulation runner
src/tools/core/           state, initialization, controller, RNG and kernels
src/tools/data_import/    catalogue and debris-population importers
src/tools/collision/      collision rates and individual-event sampling
src/tools/fragmentation/  breakup physics, cloud sampling and mass accounting
src/tools/atmosphere/     stochastic shell transport and boundary removal
src/tools/sourcesink/     launch projections, aging and disposal
src/tools/recorder/       interval event totals and population snapshots
tests/                   functional physics, recorder and runner checks
```

Each module has one `config/default_config.py`. Source/sink also has a small
`none_config.py` for the no-launch phase. Core physical and integration inputs
are in `src/tools/core/config/default_config.py`. The ESA data README records
the small-debris distribution assumptions and provenance.

## Check

```sh
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked pytest -q
```

Validation of this reduction: 80 functional tests pass. A separate seeded
comparison against the parent individual-event implementation matched all
counts, masses, and final collision tallies exactly over 300 early-state steps
and 100 steps from a dense year-150 checkpoint. This is a regression check,
not a numerical-convergence claim.

The original-module restoration was also checked directly against
`collision_opt_2.py` and `fragmentation_opt_3.py` from `cbd33e9`: all 12
collision methods and all 31 fragmentation methods remain. The original
collision sampler matched exactly for two seeds. Fragmentation state and
non-timing tallies matched the original pair handler for Python clouds,
compiled clouds, and compiled clouds with CDF tables, using the same cloud
sampler in each pairwise check. The original Python cloud sampler remains
inside its original `sample_breakups` method; its code was not moved away.
