from tools.core.controller import controller
from tools.test_tools import plot_simulation_progress

YEAR = 365.25 * 86400
growth_years = 50
nfl_years = 200
growth_config = "src/tools/sourcesink/config/none_config.py"
nfl_config = "src/tools/sourcesink/config/none_config.py"

simulation = controller(
    "src/tools/core/config/full_config.py",
    seed=43,
    overload_sourcesink_config_path=growth_config,
)

print(f"Running {growth_years} years with launches")
simulation.run_debug(duration_seconds=growth_years * YEAR, report_time=5)

simulation.module_swap(overload_launch_config_path=nfl_config)

print(f"Running {nfl_years} additional years with no launches")
# run/run_debug take an absolute end time: 30 + 100 = year 130.
simulation.run_debug(
    duration_seconds=simulation.state.time + nfl_years * YEAR, report_time=5
)
print("complete!")

plot_simulation_progress(simulation.recorder)
