"""Historical handmade default and original timestep/reservation policy."""
from tools.core.config.physical import *  # noqa: F403

dt_max = 1000000.0
n = 1
collision_window_seconds = dt_max * 10
default_module_paths = dict(
    rcp="src/tools/recorder/config/default_config.py",
    ccp="src/tools/reference/config/collision_config_opt.py",
    acp="src/tools/reference/config/atmosphere_config.py",
    fgp="src/tools/reference/config/fragmentation_config_opt.py",
    scp="src/tools/sourcesink/config/default_config.py",
)
