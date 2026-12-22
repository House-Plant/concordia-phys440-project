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

## Simulation modes and architecture

The three public simulation configs live in `src/tools/core/config/`.
`controller()` selects **full** by default; explicitly select a configuration
for a controlled experiment. All share the physical and integration settings
in `physical.py` (including the 62,500 s timestep cap).

| Config | Collision sampling | Fragmentation | Default CSV |
| --- | --- | --- | --- |
| `individual_config.py` | Compiled grouped individual-event SSA | Individual mass-corrected clouds | `results/simulation_individual.csv` |
| `tau_config.py` | Individual mode plus guarded tau leaping | Identical to individual | `results/simulation_tau.csv` |
| `full_config.py` | Original production hybrid sampler | Production bulk responses and compiled bookkeeping, shell threading | `results/simulation_fast.csv` |

Individual and tau use the same original-based physics modules and identical
survivor reuse, breakup laws and other numerical policies. Only the collision
sampler and output filename differ. Individual is a conditional numerical
reference, not an exact solution of continuous orbital dynamics.

```python
from tools.core.controller import controller

sim = controller("src/tools/core/config/individual_config.py", seed=42)
sim.run(365.25 * 86400)
```

For a timing run without CSV output:

```sh
uv run --locked python scripts/benchmark_simulation.py --config src/tools/core/config/full_config.py --years 50
```

Replace full with individual or tau to choose another mode. The report
experiment scripts continue to select the full production backend.

### Source layout

```text
src/tools/
  core/
    config/                 # physical.py and the three public modes
    compiled_kernels.py     # shared numerical kernels
  collision/
    collision.py            # original-based individual/tau
    sampling.py             # grouped SSA and tau dispatch
    full.py                 # production collision implementation
    config/
  fragmentation/
    fragmentation.py        # original-based individual/tau
    breakup_sampling.py     # individual cloud sampling helper
    full.py                 # production compiled pair processing
    binomial_tables.py
    responses.py
    config/
  atmosphere/               # one vectorized atmosphere implementation
  sourcesink/               # one launch/disposal implementation
  recorder/                 # one shared recorder
  reference/                # historical handmade modules and configs
  test_tools/               # plotting only
```

The full implementations preserve their inherited handmade base methods in
`reference/` where required. Historical original modules are retained
byte-for-byte; only the archived config paths were adjusted. The experimental
tau-plus-bulk configuration and older full-reservation controls are in
`reference/config/`, not public modes. The old acceleration package and
redundant active configs were removed.

Full mode retains guarded Poisson tau leaps (0.005 expected exposure) and
calibrated correlated moment responses for abundant eligible breakups.
Neither is an error bound on the entire trajectory. The individual and tau
modes use conditional binomial CDF sampling and the original pair handler.
See [the assumptions audit](reports/acceleration_assumptions.md) and
[measured ablations](reports/minimal_backend_audit.md).

The relocation does not preserve Python import paths embedded in old pickle
checkpoints. To resume a pre-cleanup checkpoint use the original
`panic_optimization` branch or its exact originating commit; do not assume
renaming a checkpoint makes it compatible. Existing CSV outputs remain usable.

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
