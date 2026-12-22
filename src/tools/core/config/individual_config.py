"""Original-module-first individual-event reference.

Same physical inputs, timestep and surviving-target policy as tau_config.
No collision tau leaps or aggregate breakup clouds. Exact conditional
sampling does not imply exact continuous orbital dynamics.
"""
from tools.core.config.full_config import *  # noqa: F403

default_module_paths = dict(default_module_paths)  # noqa: F405
default_module_paths.update(
    ccp="src/tools/collision/config/individual_config.py",
    fgp="src/tools/fragmentation/config/individual_config.py",
    rcp="src/tools/recorder/config/individual_config.py",
)
