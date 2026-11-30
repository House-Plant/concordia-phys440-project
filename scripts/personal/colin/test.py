from tools.core.controller import controller
from tools.test_tools import plot_simulation_progress

simulation = controller("src/tools/core/config/default_config.py", overload_sourcesink_config_path= "src/tools/core/unit_test/sourcesink_config.py")
time = simulation.step_debug()
#state = simulation.run(100000000)
print(time)

state = simulation.run_debug(duration_seconds=6.307e9, report_time=5)
print("complete!")

plot_simulation_progress(simulation.recorder)

