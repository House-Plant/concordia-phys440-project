"""High-population collision integration; physical category switches unchanged."""

# Includes the CURRENT default avoidance parameters/citations, including MOCAT
# Eq. 2 (radius, not diameter): https://arxiv.org/html/2408.15025v1#S2.SS2 .
from tools.test_tools.collision_config_opt import *  # noqa: F403

module_name = "tools.collision.minimal"
sampling = "hybrid"
adaptive_hybrid = True
hybrid = True
group_area_to_mass_bins = True
# Numerical policy change vs the default's full-step participant reservation.
reuse_surviving_targets = True
# Project heuristics inspired by tau leaping, not published accuracy guarantees:
# https://doi.org/10.1063/1.1378322 ; https://doi.org/10.1063/1.2159468 .
# Bound EXPECTED competing inventory/crater exposure; critical channels use SSA.
leap_epsilon = 0.005
bulk_minimum = 32
