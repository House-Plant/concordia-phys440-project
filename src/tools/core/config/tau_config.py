"""Individual-event reference plus guarded collision tau leaping.

Same physical inputs, timestep, reservation/survivor policy and individual
breakup sampler as individual_config. Only collision sampling differs.
"""
from tools.core.config.individual_config import *  # noqa: F403

default_module_paths = dict(default_module_paths)  # noqa: F405
default_module_paths.update(
    ccp="src/tools/collision/config/minimal_config.py",
    rcp="src/tools/recorder/config/tau_config.py",
)
