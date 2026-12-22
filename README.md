# Concordia PHYS 440 project

Python modelling and research workspace: build reusable scientific tools, then use
them in independent scripts and notebooks for simulations, analysis, and visualization.
Python 3.12 and a repository-local `.venv` are managed with uv. Shared dependencies
live in `pyproject.toml` and `uv.lock`.
VS Code, Spyder 6.1.x, and PyCharm setup routes are documented in the
[contributor guide](docs/repo-guides/CONTRIBUTOR_SETUP.md). Each uses the same
`.venv` and Git hooks; Spyder/PyCharm equivalents for the VS Code task buttons
are in [daily use](docs/repo-guides/CONTRIBUTOR_DAILY_USE.md#spyder-and-pycharm-daily-workflow).

## Scientific packages

Setup and environment sync install these shared dependencies into `.venv`:

| Package | Purpose | Import |
| --- | --- | --- |
| NumPy | Arrays and numerical calculations | `import numpy as np` |
| Matplotlib | Plots and figures | `import matplotlib.pyplot as plt` |
| SciPy | Integration, optimization, and scientific algorithms | `import scipy` |
| pandas | Tabular data and CSV analysis | `import pandas as pd` |
| SymPy | Symbolic equations and algebra | `import sympy as sp` |
| Seaborn | Statistical plots and pySSEM's plotting support | `import seaborn as sns` |
| MOCAT-pySSEM (`pyssem`) | Orbital debris source-sink modelling | `from pyssem.model import Model` |

Use these imports in shared modules, personal scripts, or notebooks with `.venv`
selected. Third-party packages are installed dependencies; your reusable code
belongs in `src/tools/`. Existing contributors can run **Project: Sync Python
environment** to get dependency updates, then restart any open notebook kernels.

[MOCAT-pySSEM](https://github.com/ARCLab-MIT/pyssem) is distributed as `pyssem`.
Its published release is currently a prerelease; this project pins
`0.1.dev465` for reproducibility. See its upstream guide for model configuration
and simulation examples.

## Where to work

| Directory | Contents |
| --- | --- |
| `src/tools/` | Reusable scientific Python modules: models, solvers, analysis, and plotting helpers |
| `scripts/` | Standalone scripts for simulations, parameter sweeps, data analysis, and generating figures |
| `scripts/testing/` | Informal scripts for trying ideas or inspecting behaviour manually |
| `scripts/personal/<name>/` | Personal scripts and data you can commit, with ignored figures and outputs; [instructions](scripts/personal/README.md) |
| `notebooks/` | Exploratory notebooks; select the project's `.venv` kernel |
| `data/raw/` | Original input datasets; small, shareable data can be committed |
| `results/` | Generated outputs; ignored by Git except the empty-directory placeholder |
| `reports/` | Scientific write-up, bibliography, and selected figures/tables worth committing |
| `tests/` | Automated scientific checks with definite pass/fail results |

Add a module such as `src/tools/simulation.py` and import it with
`from tools.simulation import ...`. Setup installs `tools` into `.venv` in
editable mode, so saved source changes are available without reinstalling.
Standalone scripts in `scripts/` can import those modules too; they do not need
`__init__.py`. With `.venv` selected, open a script and choose **Run Python File in
Terminal** in VS Code. For example, the existing formatting experiment is
`scripts/personal/colin/linting-test-1.py`. From a terminal at the repository root,
you can also run it with:

```sh
uv run --locked python scripts/personal/colin/linting-test-1.py
```

Use `scripts/testing/` for "run this and inspect the plot"; use `tests/` for
"automatically verify this answer is correct." Shared scripts are covered by Ruff,
but are not automatically executed by **Project: Run checks** or CI.
Shared functions that other scripts need belong in `src/tools/`.

Personal experimentation folders are provided under `scripts/personal/` for
`colin`, `naomi`, `sabrina`, `jaeden`, and `eshaal`.
Keep scripts directly in your personal folder and datasets in its `data/` folder;
both can be committed and shared. Your `figures/` and `outputs/` contents stay
local and are ignored by Git. Coordinate before editing another person's folder.
Ruff linting, formatting, and import sorting are disabled under `scripts/personal/`.

Once a runnable package module exists, use **Terminal → Run Task → Project: Run
Python module** and enter `tools.simulation`. Notebooks belong in `notebooks/`;
the installed package works there too. Open the repository root in VS Code and
run scripts from a terminal at that root. Tasks and VS Code notebook kernels
start there too, so data/output paths are `data/raw/...` and `results/...`.
If using another launcher or an existing terminal, check its working directory.

## Simulation performance modes

`src/tools/core/config/opt_config.py` selects the accelerated simulation. It keeps
the current default's ESA initialization, avoidance, size-dependent disabling,
NASA breakup law, mass bookkeeping, launches, retirement and atmospheric model.
Physical inputs are inherited from the default rather than copied. Numba compiles the
numerical loops; initial compilation and response calibration are cached locally.
Output goes to `results/simulation_fast.csv` as monthly population snapshots with
all collisions accumulated over each recorded interval (`dt_s`).

The fast mode uses controlled numerical approximations for abundant channels:
Poisson tau leaps with a 0.5% expected competing-inventory/crater-mass exposure guard, and
correlated moment responses calibrated from the original mass-corrected breakup
sampler for batches of at least 128 breakups with reference mass at most 10 kg.
Calibration integrates residual-deposit probabilities analytically and uses
importance sampling for rare area-to-mass outcomes; interpolation preserves
expected mass between grid points.
Well-populated outcomes retain their calibrated covariance; rare outcomes use
nonnegative counts with the calibrated mean and variance, including bursty
emissions. Cross-correlations involving these rare outcomes are approximated.
Low-count channels and larger breakups remain individually sampled. The largest
single-breakup diagnostic excludes bulk events. Grid resolution, calibration
sample count, timestep and leap tolerance are explicit convergence controls in
`src/tools/acceleration/`. A fixed seed is reproducible within a mode; random
draw order differs between modes.

For compiled individual-event sampling with the current default timestep and inventory
policy, select `src/tools/acceleration/exact_config.py` instead. It writes
`results/simulation_exact.csv`. The original Python implementations remain in
`src/tools/test_tools/` for differential validation.

Reproduce timing and save a complete restart checkpoint without overwriting old
results:

```sh
uv run --locked python scripts/benchmark_simulation.py --accelerated --hybrid --reuse-survivors --collision-target 1000000000000 --dt-max 62500 --workers 4 --bulk-mass-limit 10 --years 200 --checkpoint results/benchmarks/year200.pkl --record results/benchmarks/year200.csv
```

`scripts/validate_acceleration.py CHECKPOINT` compares individual-event and bulk
processing from the same late state across eight independent random streams.
Checkpoints include populations, tracked masses, random streams and controller
history; CSV snapshots alone cannot restore a simulation. Load only trusted
pickle checkpoints.

The current model alignment, citations and numerical limitations are in
[the assumptions audit](reports/acceleration_assumptions.md). Earlier timings in
[the historical acceleration report](reports/acceleration.md) used a different
physical scenario and are retained with that provenance.



### Three selectable global configurations

Use these three explicit entry points in `src/tools/core/config/`:

| Global config | Collision | Fragmentation | Output |
| --- | --- | --- | --- |
| `individual_config.py` | Grouped compiled SSA, no tau | Original pair loop, individual compiled clouds | `results/simulation_individual.csv` |
| `tau_config.py` | Same, with guarded tau leaps when eligible | Exactly the same as individual | `results/simulation_tau.csv` |
| `full_config.py` | Existing production SSA/tau | Existing compiled common-pair path, bulk responses, shell threading | `results/simulation_fast.csv` |

Individual and tau have identical physical inputs, 62,500 s outer cap,
inactive absolute event target, survivor reuse, and breakup sampler.
Only the collision sampling dispatch differs (and the recorder filename).
Keeping survivor reuse in both is intentional: otherwise the comparison
would change the reservation policy as well as tau. The individual mode
is a conditional sampling reference, not exact continuous orbital dynamics.
For timestep convergence, vary the common cap independently. The older
handmade default and exact_config remain available for original reservation
policy tests. The historical opt_config is unchanged; full_config aliases it.
The experimental minimal_config (tau plus bulk clouds with original pair loop)
remains available for the earlier ablation work; it is not one of these three
comparison modes. Existing report scripts still use their original production
configurations, preserving reproducibility.

```sh
uv run --locked python scripts/benchmark_simulation.py --config src/tools/core/config/individual_config.py --years 1
uv run --locked python scripts/benchmark_simulation.py --config src/tools/core/config/tau_config.py --years 1
uv run --locked python scripts/benchmark_simulation.py --config src/tools/core/config/full_config.py --years 1
```

The benchmark script suppresses CSV by default; pass `--record PATH` to
record benchmark data. Normal controller runs use the mode's output above.

### Original-module-first candidate

The report-finalization branch includes an experimental backend copied from
`collision_opt_2` and `fragmentation_opt_3`, with narrow, independently
selectable numerical helpers. Existing production and reference configs are
unchanged until the candidate passes the timing and scientific checks.

```sh
uv run --locked python scripts/benchmark_simulation.py --config src/tools/core/config/minimal_config.py --years 50
uv run --locked pytest -q tests/test_minimal_backend.py tests/test_state_mass.py
uv run --locked python scripts/ablate_minimal_backend.py --full-run --growth-years 50 --nfl-years 100 --seeds 42 --variants production minimal_adaptive --output results/benchmarks/minimal_full_compare.json
```

See [the minimal-backend audit](reports/minimal_backend_audit.md) for measured
ablations, original-module preservation, physical/numerical distinctions,
and the remaining acceptance criteria.

## Repository infrastructure

All setup/check/synchronization scripts and their tests live under `maintenance/`
and `maintenance/tests/`. The scientific directories above contain no repository
automation or workflow tests. `docs/` holds repository user guides; scientific
reports belong in `reports/`. `.github/` and `.vscode/` hold platform integration
files. Shared Python, Git, and dependency configuration stays at the root.

Empty content directories use `.gitkeep` placeholders so they appear in a clone.
Remove a placeholder once its directory contains tracked project files.
`results/` and personal figure/output folders stay ignored for generated or
local files. For large or private data, agree on storage and ignore rules before
adding it to Git.

## Guides and setup

- [First-time contributor setup](docs/repo-guides/CONTRIBUTOR_SETUP.md)
- [Daily use: editing, notebooks, packages, branches, and PRs](docs/repo-guides/CONTRIBUTOR_DAILY_USE.md)
- [Maintainer setup and upkeep](docs/repo-guides/MAINTAINER_SETUP.md)

Follow [contributor setup](docs/repo-guides/CONTRIBUTOR_SETUP.md) for your editor.
In VS Code, install the recommended extensions and run **Terminal → Run Task →
Project: First-time setup**. Spyder/PyCharm users run the same bootstrap from a
terminal and configure their interpreter and Git GUI using the guide. The shared
development environment includes Spyder 6.1 console support and `ipykernel` for
notebooks; installing the IDE application is separate.
Then use **Save → Stage/select changes → Commit → Push → Open PR** on a task branch.

The workflow implementation brief is kept under
[docs/maintenance/](docs/maintenance/CODEX_REPO_WORKFLOW_SETUP.md).
Use the contributor and maintainer guides for current paths and commands.
