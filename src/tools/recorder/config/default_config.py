"""Recorder default config"""

# you need to specify the module you want to use here in the config, this is how the algorithm knows how to use it.
# module_name = "tools.module.module"

module_name = "tools.recorder.recorder"

# Relative to the working directory; replaced when a new recorder is initialized.
output_path = "results/simulation.csv"

# Minimum simulated seconds between snapshots, independent of the physics dt.
# Default: one twelfth of a Julian year. Set to 0 for explicit per-step output.
# The controller flushes a shorter final interval when the run ends.
record_interval_seconds = 365.25 * 86400 / 12
