"""Fragmentation config: only debris of 1 cm and larger can disable an active satellite."""

# Module the initializer imports to build FragmentationModule
module_name = "tools.fragmentation.fragmentation"

# Projectiles smaller than 1 cm still make fragments, but do not disable the satellite
disable_min_projectile_length_m = 0.01
