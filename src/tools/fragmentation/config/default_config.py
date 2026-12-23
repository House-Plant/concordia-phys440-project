"""Fragmentation module config (NASA Standard Breakup Model).

The initializer imports the module named in module_name and passes this whole
file to FragmentationModule(...). Any setting left out falls back to
Default_Config in fragmentation.py.
"""

# Module the initializer imports to build FragmentationModule

# Name of this module's persistent random stream in state.rng(...)
rng_component = "fragmentation"

# Catastrophic if (1/2) m_p v^2 / m_t >= 40 J/g (stored in J/kg)
catastrophic_threshold_JperKg = 40000.0

# N(>= L_c) = 0.1 * M^0.75 * L_c^-1.71
fragment_coefficient = 0.1
mass_exponent = 0.75
length_exponent = -1.71

# "fixed": SBM total number (stochastically rounded); "poisson": Poisson per length bin
fragment_count_sampling = "fixed"

# Maximum non-catastrophic disabling probability. Size dependence uses NASA
# OTPS (2024), Appendix A, Fig. A-1: https://ntrs.nasa.gov/citations/20240003484.
# Anchors: 0.01% at 1 mm, 10% at 1 cm, 100% at 10 cm (model assumptions).
disable_probability_active = 1.0
size_dependent_disabling = True

# Physical limits on the fragment cloud
cap_length_at_parent_size = True
enforce_mass_conservation = True

# Fragments outside the area-to-mass edges go into the end bins (True) or are dropped (False)
clip_area_to_mass_to_edges = True

# Sub-intervals per length bin when averaging the area-to-mass distribution
area_to_mass_substeps = 5

module_name = "tools.fragmentation.fragmentation"
cdf_tables = True
scalar_bookkeeping = True
cached_pairs = True

# Retain the original Python sampler in this module; use its compiled helper.
sampling = "compiled"
