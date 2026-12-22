"""Shared individual-breakup configuration for individual and tau modes."""

# Inherit the current NASA OTPS disabling assumptions and SBM citations unchanged.
# Active hits use the inherited default handler, including geometric-bin size
# and log-log lethality interpolation; no response table replaces that decision.
from tools.fragmentation.config.physics import *  # noqa: F403

module_name = "tools.fragmentation.fragmentation"
sampling = "compiled"
cdf_tables = True
scalar_bookkeeping = True  # Same state operations without temporary arrays.
cached_pairs = True  # Reuse counts within the original pair handler.
hybrid = False
parallel_shells = 0  # Original serial pair loop.
# Computational controls chosen in this project, not NASA physical thresholds.
# CLT motivates aggregate moments for many iid clouds, but 128/10 kg do not
# guarantee tail accuracy. See kernels.aggregate_response and the assumptions
# report for omitted rare-cell correlations and higher moments.
bulk_minimum = 128
bulk_mass_limit_kg = 10.0
# Refine both grid/sample count and vary response_seed: calibration error remains
# fixed across simulation seeds when a cached response is reused.
response_resolution = 64
response_samples = 32768
response_seed = 731
