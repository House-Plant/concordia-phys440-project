"""Experimental minimal-change backend; not the report production default."""

from tools.core.config.opt_config import *  # noqa: F403

default_module_paths = dict(default_module_paths)  # noqa: F405
default_module_paths.update(
    ccp="src/tools/collision/config/minimal_config.py",
    fgp="src/tools/fragmentation/config/minimal_config.py",
)
