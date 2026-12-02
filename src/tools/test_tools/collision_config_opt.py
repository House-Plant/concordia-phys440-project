"""Collision default config"""

# you need to specify the module you want to use here in the config, this is how the algorithm knows how to use it.
# module_name = "tools.module.module"

module_name = "tools.test_tools.collision_opt_2"

active_active = True
active_derelict = True
active_debris = True
derelict_derelict = True
derelict_debris = True
debris_debris = True

# MOCAT assumptions, not measured success rates: https://arxiv.org/html/2408.15025v1
active_active_avoidance = 1.0
active_inactive_avoidance = 0.99
