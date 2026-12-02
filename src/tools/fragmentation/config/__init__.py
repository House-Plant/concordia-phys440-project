"""Location to put various versions of your config files.

Each version is its own .py file in this folder. The initializer reads it as
module_configs["fgp"]: it imports module_name, then passes the whole file to
FragmentationModule(...).

Every version needs module_name. A version only has to list the settings it
changes; anything left out falls back to Default_Config in fragmentation.py.

Versions in this folder:
    default_config.py           all settings written out
    poisson_config.py           Poisson number of fragments per length bin
    power_law_check_config.py   pure power law, for checking the -1.71 slope
    half_disable_config.py      half of non-catastrophic hits disable a satellite
    lethal_1cm_config.py        only debris of 1 cm and larger disables a satellite
"""
