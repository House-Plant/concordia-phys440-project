"""Compiled default collision/avoidance law and default reservation policy.

Grouping is exact while size groups share the same radius/avoidance coefficient;
random draw order differs from the standalone default collision_opt_2 sampler.
"""

from tools.test_tools.collision_config_opt import *  # noqa: F403

module_name = "tools.acceleration.collision"
hybrid = False
reuse_surviving_targets = False
group_area_to_mass_bins = True
