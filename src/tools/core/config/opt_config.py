"""Accelerated execution of the CURRENT default physical experiment.

Import the default's initialization, grid, atmospheric inputs and satellite
properties instead of maintaining a second physical configuration. This includes
ESA/SATCAT background assumptions and optional joint-population imports. Shared
source/sink code retains the default's launch projection, fixed service lifetime
and PMD assumptions/citations; see reports/environment_inputs.md.

In particular, 15 years is a planned-lifetime scenario, and 90% PMD is the
benchmark cited in the shared source config (ESA 2026, Sec. 7.2), not a fleet fit:
https://www.sdo.esoc.esa.int/publications/Space_Environment_Report_I10R1_20260908.pdf .
Retirement precision is limited by age cells (currently one year), and successful
PMD is immediate removal. Launches occur before age progression within a step.
"""

from tools.core.config.default_config import *  # noqa: F403

# Copy before overriding: importing this experiment must not mutate the default.
default_module_paths = dict(default_module_paths)  # noqa: F405
default_module_paths.update(
    rcp="src/tools/acceleration/recorder_config.py",
    ccp="src/tools/acceleration/collision_config.py",
    acp="src/tools/acceleration/atmosphere_config.py",
    fgp="src/tools/acceleration/fragmentation_config.py",
)

# Numerical choices, not physical parameters or literature-prescribed tolerances.
# 62,500 s caps source/collision/fragmentation/drag operator splitting. Earlier
# timestep comparisons used the PREVIOUS physical scenario; repeat convergence
# checks for current inputs. One-shell atmospheric transport still loses flux
# when |dh/dt|*dt/shell_width is large, especially in the lowest shells.
dt_max = 62500.0
# Keep the legacy absolute event-count cap inactive; hybrid eligibility instead
# checks expected per-pool depletion/crater-mass exposure (not total error).
n = 10**12
collision_window_seconds = dt_max * 10
