"""Fragmentation config: pure NASA SBM power law, for checking the -1.71 slope."""

# Module the initializer imports to build FragmentationModule
module_name = "tools.fragmentation.fragmentation"

# No cap at parent size and no mass removal, so nothing bends the distribution
cap_length_at_parent_size = False
enforce_mass_conservation = False
