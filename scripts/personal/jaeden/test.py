import pandas as pd
from tools.core.controller import controller

simulation = controller("src/tools/core/unit_test/dummy_config.py", overload_sourcesink_config_path = "src/tools/sourcesink/config/default_config.py")
state = simulation.run(10000)
print(state.active_counts)