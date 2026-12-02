"""Fragmentation module config (NASA Standard Breakup Model).

The initializer imports the module named in module_name and passes this whole
file to FragmentationModule(...). Any setting left out falls back to
Default_Config in fragmentation.py.
"""

# Module the initializer imports to build FragmentationModule
module_name = "tools.fragmentation.fragmentation"

# Name of this module's persistent random stream in state.rng(...)
rng_component = "fragmentation"

# Catastrophic if (1/2) m_p v^2 / m_t >= 40 J/g (stored in J/kg)
catastrophic_threshold_JperKg = 40000.0

# N(>= L_c) = 0.1 * M^0.75 * L_c^-1.71
fragment_coefficient = 0.1
mass_exponent = 0.75
length_exponent = -1.71

# Power law used up to 1 m (Krisko 2011); larger fragments come from mass conservation
power_law_max_length_m = 1.0

# "fixed": SBM total number (stochastically rounded); "poisson": Poisson per length bin
fragment_count_sampling = "fixed"

# Probability that a non-catastrophic hit turns an active satellite into a derelict
disable_probability_active = 1.0

# Only projectiles at least this long can disable a satellite (0.0 = any size, 0.01 = 1 cm and up)
disable_min_projectile_length_m = 0.0

# Physical limits on the fragment cloud
cap_length_at_parent_size = True
enforce_mass_conservation = True

# Fragments outside the area-to-mass edges go into the end bins (True) or are dropped (False)
clip_area_to_mass_to_edges = True

# Sub-intervals per length bin when averaging the area-to-mass distribution
area_to_mass_substeps = 5

# Maximum number of events sampled together in one numpy array (limits memory use)
event_chunk_size = 256

# Print the summary table automatically when the Python program ends (after the controller's run)
print_summary_at_exit: True
