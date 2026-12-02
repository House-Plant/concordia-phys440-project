"""Compiled individual-event mode with the CURRENT default experiment/timestep.

Exact refers to conditional collision and breakup sampling, not to orbital
physics, histogram closure or the source/drag operator splitting.
"""

from tools.core.config.default_config import *  # noqa: F403

default_module_paths = dict(default_module_paths)  # noqa: F405
default_module_paths["ccp"] = "src/tools/acceleration/collision_exact_config.py"
default_module_paths["fgp"] = "src/tools/acceleration/fragmentation_exact_config.py"
default_module_paths["rcp"] = "src/tools/acceleration/recorder_exact_config.py"
default_module_paths["acp"] = "src/tools/acceleration/atmosphere_config.py"
