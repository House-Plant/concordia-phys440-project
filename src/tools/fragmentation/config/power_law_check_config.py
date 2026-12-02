"""Fragmentation config: pure NASA SBM power law, for checking the -1.71 slope."""

# Module the initializer imports to build FragmentationModule
module_name = "tools.fragmentation.fragmentation"

# No 1 m limit, no cap at parent size and no mass conservation, so nothing bends the distribution
power_law_max_length_m = 1000.0
cap_length_at_parent_size = False
enforce_mass_conservation = False
