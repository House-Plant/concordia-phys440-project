"""Compiled individual-event mode with the CURRENT default experiment/timestep.

Exact refers to conditional collision and breakup sampling, not to orbital
physics, histogram closure or the source/drag operator splitting.
"""

from tools.reference.config.core_config import *  # noqa: F403

default_module_paths = dict(default_module_paths)  # noqa: F405
default_module_paths["ccp"] = "src/tools/reference/config/collision_exact_config.py"
default_module_paths["fgp"] = "src/tools/reference/config/fragmentation_exact_config.py"
default_module_paths["rcp"] = "src/tools/reference/config/recorder_exact_config.py"
default_module_paths["acp"] = "src/tools/atmosphere/config/default_config.py"
