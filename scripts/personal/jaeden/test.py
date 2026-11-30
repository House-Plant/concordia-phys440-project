import pandas as pd
from tools.core.controller import controller
from tools.test_tools import plot_simulation_progress

simulation = controller("src/tools/core/unit_test/dummy_config.py", overload_sourcesink_config_path = "src/tools/sourcesink/config/default_config.py", overload_recorder_config_path = "src/tools/recorder/config/default_config.py")
state = simulation.run_debug(6.307e9,report_time=5)
print(state.active_counts)
plot_simulation_progress(simulation.recorder)
print("Simulation complete.")
