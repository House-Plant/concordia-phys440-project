<<<<<<< HEAD
"""Parameters for the atmospheric decay module."""

module_name = "tools.atmosphere.atmosphere"

earth_mu_m3_s2 = 3.986004418e14
earth_radius_m = 6371000.0
debris_drag_coefficient = 2.2
=======
"""Parameters specific to the atmospheric decay module (SI units)."""

# you need to specify the module you want to use here in the config, this is how the algorithm knows how to use it.
# default_module_paths = {"ccp": "src/tools/module/config/module_config.py"}

config = {
    "model": "stochastic_shell_decay",
    "parameters": {
        "earth_mu_m3_s2": 3.986004418e14,
        "earth_radius_m": 6371000.0,
        "debris_drag_coefficient": 2.2,
    },
    "input_paths": {},
}
>>>>>>> 908fe9f0a7859246cf45e334d1f5e5a639cab463
