"""Experimental minimal-change backend; not the report production default."""

from tools.core.config.full_config import *  # noqa: F403

default_module_paths = dict(default_module_paths)  # noqa: F405
default_module_paths.update(
    ccp="src/tools/collision/config/tau_config.py",
    fgp="src/tools/reference/config/fragmentation_bulk_config.py",
)
