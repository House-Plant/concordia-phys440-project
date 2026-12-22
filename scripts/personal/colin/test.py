from tools.core.controller import controller
from tools.test_tools import plot_simulation_progress

simulation = controller("src/tools/core/config/full_config.py",seed=43)
time = simulation.step_debug()
#state = simulation.run(100000000)
print(time)

state = simulation.run_debug(duration_seconds=6.307e9, report_time=5)
print("complete!")

plot_simulation_progress(simulation.recorder)

