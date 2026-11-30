"""Fragmentation config: Poisson number of fragments in each length bin."""

# Module the initializer imports to build FragmentationModule
module_name = "tools.fragmentation.fragmentation"

# Independent Poisson draw per length bin instead of the fixed SBM total
fragment_count_sampling = "poisson"
