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

from tools.core.config.physical import *  # noqa: F403

# Copy before overriding: importing this experiment must not mutate the default.
default_module_paths = dict(
    rcp="src/tools/recorder/config/full_config.py",
    ccp="src/tools/collision/config/full_config.py",
    acp="src/tools/atmosphere/config/default_config.py",
    fgp="src/tools/fragmentation/config/full_config.py",
    scp="src/tools/sourcesink/config/default_config.py",
)

# Integration controls are inherited from physical.py.
