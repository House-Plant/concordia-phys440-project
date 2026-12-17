# Research experiment scripts

Run from the repository root with the existing project environment. These are
standalone simulation experiments; they are not pytest tests. Each script can
also be opened and run like the personal `test_nfl.py` script.

| Script | Default experiment |
| --- | --- |
| `test_growth.py` | Linear launches for 30 or 50 years, then 100 years without launches; PMD 90%, 95%, 99%; seeds 42-51. **60 runs.** |
| `test_no_launch.py` | No launches from initialization; the same compliance levels and seeds. **30 runs**, each recorded at years 130 and 150 to match both growth horizons. |
| `test_numerics.py` | Linear launches for 50 years, then 100 without launches, 90% PMD, seeds 42-44. Baseline plus five independently changed numerical controls. **18 runs.** |
| `test_launch_models.py` | The growth matrix repeated with the existing constant, moderate and high launch configurations. **180 runs.** |

The matrix values are proposed project experiments, not literature-prescribed
thresholds. The no-future-launch protocol and inherited physical assumptions are
described in [the model audit](../../reports/acceleration_assumptions.md).
No cumulative-damage law or automatic Kessler classification is introduced.

## Run the experiments

Start with the numerical comparisons, then the core growth/control experiments.
The launch-model extension is a larger optional batch; its arguments can select
the scenarios suggested by the first results.

```sh
uv run --locked python scripts/experiments/test_numerics.py
uv run --locked python scripts/experiments/test_growth.py
uv run --locked python scripts/experiments/test_no_launch.py
uv run --locked python scripts/experiments/test_launch_models.py
```

Runs execute sequentially, reusing the existing Numba/response caches. The
fragmentation module already uses four workers. Each completed case shuts down
its worker pool. Avoid starting several full scripts together on the 8 GiB
machine; runtime and disk use depend strongly on the launch scenario.

Add `--dry-run` to print the cases without running or writing anything. Reduce
the matrix with command-line options:

```sh
uv run --locked python scripts/experiments/test_growth.py --growth-years 30 --pmd 0.9 0.99 --seeds 42 43
uv run --locked python scripts/experiments/test_no_launch.py --end-years 130 150 --pmd 0.9 --seeds 42
uv run --locked python scripts/experiments/test_numerics.py --variants baseline half_timestep tight_leap --seeds 42
uv run --locked python scripts/experiments/test_launch_models.py --models moderate --growth-years 20 30 --seeds 42 43
```

For a short end-to-end check:

```sh
uv run --locked python scripts/experiments/test_growth.py --growth-years 0.02 --nfl-years 0.04 --pmd 0.95 --seeds 43
uv run --locked python scripts/experiments/test_no_launch.py --end-years 0.02 0.04 --pmd 0.99 --seeds 43
```

`--pmd` takes fractions, so 95% is `0.95`. Every case generates both a growth
configuration and a no-launch configuration with the same compliance. Existing
source configuration files and the shared recorder are not edited.

## Saved data

Every invocation creates a new `results/experiments/<suite>_<unique_id>/`.
Use `--output PATH` for an explicit **new** directory. Existing directories are
not overwritten; exceptions propagate normally and no cases are silently skipped.

The suite contains its case list in `suite.json` and a `summary.csv` updated after
each completed run. Each case directory contains:

- `simulation.csv`: the existing shell recorder's size/age histograms, collision
  totals and tracked mass columns, including the initial condition.
- `environment.csv`: compact whole-environment snapshots and interval budgets.
- `metadata.json`: effective configurations, PMD before/after the swap, numerical
  overrides, source/input hashes, completion status and wall time.
- `summary.json`: endpoint populations, growth factors since launch cessation,
  final-window population change, catastrophic intact-object collisions and
  fragmentation/atmosphere budgets.
- The generated controller/module configuration files used by that run.

The no-launch control has two summary observations of the **same trajectory**;
they are not two independent seeds. Its year-130 observation matches a
30+100-year experiment and its year-150 observation matches a 50+100-year one.

## Reading the metrics

`environment.csv` has `time_s`, `year`, `dt_s`, and `years_since_launch_stop`.
Its first row is the initial condition with `dt_s=0`. Later populations/masses
are endpoint snapshots and event/process columns cover the preceding interval.
Divide interval events by `dt_s/YEAR` for events per year. Size-bin counts are
independent; `debris_ge_0.001_m`, `debris_ge_0.01_m` and `debris_ge_0.1_m` are
cumulative populations above those minimum characteristic lengths.

`sourcesink_delta_*`, `fragmentation_delta_*`, and `atmosphere_delta_*` are
signed inventory changes measured around the original module calls. Atmospheric
count changes are negative removals; transfers between shells cancel globally.
Fragmentation deltas include both production and consumption, plus surviving
target rebinning. `fragments_added_*` records gross new-cloud production from the
existing fragmentation tallies. Mass deltas describe tracked state changes;
closure of this observational ledger is not empirical physical validation.

`catastrophic_intact_events` counts collisions involving at least one active or
derelict spacecraft. It is an event count, not the number of spacecraft destroyed.
Pair-specific catastrophic/noncatastrophic columns retain that distinction.
`collision_events` counts scheduled collisions; `collisions` and `skipped_events`
come from the fragmentation tallies. Check skipped events when interpreting
differences between scheduled and processed events.

The standard shell CSV remains compatible with the existing plotting tools.
Whole-environment metrics do not require loading all the shell/age data at once.
CSV files are not restart checkpoints.

## Numerical checks and interpretation

`test_numerics.py` changes one control per variant:

| Variant | Change from the current baseline |
| --- | --- |
| `half_timestep` | Maximum timestep 31,250 s instead of 62,500 s |
| `tight_leap` | Expected leap exposure 0.0025 instead of 0.005 |
| `double_response_samples` | 65,536 calibration samples instead of 32,768 |
| `double_response_resolution` | 128 response nodes per mass doubling instead of 64 |
| `other_response_seed` | Calibration seed 732 instead of 731 |

Extra response configurations build/cache new calibration tables, so initial
timings include that work. The original physical parameters stay inherited.
Compare ensembles rather than expecting matching trajectories across numerical
variants. Three seeds provide an initial diagnostic, not a precision error bound.
The existing `scripts/validate_acceleration.py` also supports local individual-event
versus bulk comparisons from a trusted full-state checkpoint.

All cases explicitly stop at the launch cutoff, requested endpoints and the
start of each final 50-year analysis window. These are controller integration
boundaries, with final partial recorder intervals flushed. Short smoke runs use
the entire no-launch period when it is shorter than 50 years. Recording within
these segments never clips additional physics steps or draws random numbers.

Use post-launch size-resolved growth, collision rates and production/removal
balances to describe outcomes. Persistent debris alone is not proof of sustained
growth. Compare medians and ensemble spread before attaching cascade labels;
these scripts deliberately make no universal threshold claim.

## Independent MOCAT-pySSEM comparisons

`run_pyssem.py` runs the pinned `pyssem==0.1.dev465` independently. It does not
run or change the stochastic controller. Give it one or more completed experiment
suite directories. Cases with the same physical settings share one reference;
ten realization seeds do not require ten reference runs. Numerical variants
share the physical reference but retain separate comparison ensembles.

```sh
# Inspect the number of reference scenarios without writing or running anything.
uv run --locked python scripts/experiments/run_pyssem.py results/experiments/growth_1796258060810452000 --dry-run

# Compare all six scenarios in the existing 60-realization growth suite.
uv run --locked python scripts/experiments/run_pyssem.py results/experiments/growth_1796258060810452000

# Restart native references from shared populations at launch cessation.
uv run --locked python scripts/experiments/run_pyssem.py results/experiments/growth_1796258060810452000 --from-launch-cutoff

# Select just one physical scenario and its ten realizations.
uv run --locked python scripts/experiments/run_pyssem.py results/experiments/growth_1796258060810452000 --growth-years 50 --pmd 0.9

# Generate references before stochastic runs are available: 6 + 3 + 18 scenarios.
uv run --locked python scripts/experiments/run_pyssem.py --matrix all --dry-run
uv run --locked python scripts/experiments/run_pyssem.py --matrix no_launch
```

Replace the example suite path with the desired experiment directory. Multiple
suite paths may be passed together. Only completed cases are selected. Passing
the same suite twice does not duplicate realizations; duplicate seed/variant
replicates from different suites are rejected. Reference-only matrix mode uses
current inputs and generates no ensemble comparisons. It offers `growth`,
`no_launch`, `launch_models` and `all`; the default is `growth`.

Every invocation writes a new `results/pyssem/reference_<unique_id>/` directory.
`--output PATH` chooses an explicit **new** directory. Existing directories and
stochastic outputs are not overwritten. Each scenario saves effective input
metadata, adapter hashes, native species/mass bounds, launch inputs, shell and
whole-environment CSVs, timings and endpoint summaries. Saved initialization
input hashes are checked before reconstructing populations. If the catalogue or
initialization implementation has changed, use the original inputs rather than
silently pairing different initial environments.

For completed ensembles, `comparisons/<variant>/` contains CSVs and PNG plots
for the whole environment and the 300–400, 500–600 and 1150–1250 km regions.
These 100 km windows combine complete 50 km shells around the paper's target
altitudes. `--altitudes` and `--region-half-width` select different regions whose
bounds must align with saved shells. Plots compare active satellites and total
inactive objects (derelicts plus fragments). They show the stochastic mean and
the 10th–90th percentile across realizations. Bands describe realization spread,
not uncertainty bounds for the mean. Research endpoint snapshots are interpolated
onto the reference output grid for plotting.

The default minimum fragment length is the project's full **0.001 m** cutoff;
the default output interval is 1/12 year. Launch rates use the project's fitted
constant, linear or logistic projection. The ODE solve splits exactly at launch
cessation and retains the same PMD afterwards. Saved observation endpoints and
their final 50-year window boundaries are included explicitly. `--rtol` and
`--atol` control the BDF solver; both default to `1e-6`.

### What is matched and what remains different

With `--from-launch-cutoff`, each reference starts at the mean joint population
of its saved stochastic ensemble at year 30 or 50. No launches occur during the
following 100-year integration. The original stochastic growth phases are
replayed without recording, and their cutoff age/length inventories and shell
mass totals must match the saved CSVs before their missing A/M distributions are
used. Verified snapshots are cached under `results/pyssem/cutoff_states/`; this
preparation does not rerun the stochastic no-launch phase or overwrite research
files. `--snapshot-cache` changes the cache location. `--prepared-cutoffs` can
instead load already prepared per-scenario NPZ/JSON files; `--wait-for-prepared`
supports a separate sequential reconstruction process.

Native fixed-mass species use pooled mean masses per joint length/A-to-M cell
across shells, preserving total initial debris mass. Per-shell debris masses and
satellite ages cannot remain independently resolved in that native description;
intact species retain the original representative satellite mass. These are
model-mapping limitations, not exact population-dynamics equivalence. Plots retain
absolute experiment years and the original layout, means and realization bands.
The summary script detects this protocol and labels the shared-cutoff comparison;
each setting's own initial inactive inventory is shown in the endpoint figure.

The adapter supplies the saved initial counts, shell volumes, satellite
properties, prescribed 10 km/s encounter speed, atmospheric density values and
size-dependent avoidance law. Native pySSEM equations supply continuous PMD,
collision population losses, its self-pair convention and mass-binned NASA
breakup yields. The density attached to each outgoing native drag flux is the
project's saved midpoint density; pySSEM still evaluates the orbital-radius
factor at shell boundaries. Active satellites remain subject to drag.

This is a reference-model comparison, not a claim that both models implement
identical physics. In particular:

- Native retirement is exponential in time; the project's age-binned fixed
  service lifetime is collapsed when initializing pySSEM.
- Populated length/A-to-M cells are grouped by representative mass. Their native
  fixed areas are initial count-weighted averages. These mass species cannot be
  presented as independently resolved length classes later in the trajectory.
- Native PMD receivers also receive fragments in their mass range. For that
  reason the comparison reports all inactive objects together; it does not label
  the receiver population as a pure derelict count.
- The reference retains native collision removal, A/M sampling and mass-bin
  behavior, including the pinned circular caller's RBflag/source_sinks argument
  order. It does not add the project's size-dependent disabling, tracked crater
  erosion, per-cloud mass correction or evolving mean masses.
- Nonlinear stochastic population dynamics need not have a mean equal to the
  deterministic ODE trajectory. Neither agreement nor disagreement alone
  determines the probability of a cascade.

Each scenario's `metadata.json` repeats these limitations. Do not interpret
aggregate inactive-count agreement as verification of size-resolved growth,
mass closure, collision-event counts or a 50% cascade threshold. Those require
additional matching of model definitions and separate diagnostics.

### Breakup calibration and runtime

The upstream circular breakup routine constructs a sampled coefficient table
before ODE integration. At a 1 mm cutoff its temporary arrays can be large.
The adapter evaluates the upstream scalar A/M parameter formulas in bounded
chunks, with the same distribution and native supersampling ratio (`SS=20`).
Chunking changes random draw order. It reuses one seeded native breakup histogram
for equivalent shells, which have identical inputs at the prescribed fixed
speed. This shares calibration noise across those shells rather than introducing
independently sampled coefficient noise at each altitude.

Small numeric tables are cached under `results/pyssem/calibration/`, keyed by
native implementation, pair inputs, mass bounds, minimum length and calibration
seed. Installed pySSEM files are not edited. Temporary function substitutions
and NumPy random state are restored after model construction. This adapter is
intended for the sequential standalone runner, not simultaneous calls from
threads in the same Python process. `--calibration-seed` varies reference table
noise independently of stochastic realization seeds; `--cache` chooses another
cache directory.

The first full 50+100-year, 90% PMD reference with the 1 mm cutoff took about
34 seconds for setup and integration on the project machine, before comparison
plotting. Runtime varies with the scenario and available tables. A larger
`--minimum-length` can be used as an explicit sensitivity; it excludes smaller
initial debris and its future interactions and is not the full default model.

Verification includes the native A/M formula, cached histogram/RNG behavior,
population and mass mapping at initialization, analytic launch integrals, exact
launch cessation, native PMD against its analytic exponential solution, scenario
counts and ensemble statistics:

```sh
uv run --locked pytest -q tests/test_pyssem_reference.py
```
