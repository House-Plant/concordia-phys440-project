from types import SimpleNamespace

import numpy as np
import pytest

from tools.collision.collision import CollisionModule
from tools.collision.config import default_config as collision_config_opt


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("avoidance", [False, True])
def test_avoidance_rate_multipliers_and_cached_channels(reverse, avoidance):
    config = SimpleNamespace(
        **{k: v for k, v in vars(collision_config_opt).items() if not k.startswith("_")}
    )
    if not avoidance:
        config.active_active_avoidance = config.active_inactive_avoidance = 0.0
    module = CollisionModule(config)
    state = SimpleNamespace(
        relative_speed_m_s=[10000.0],
        shell_volumes_m3=[1e18],
        satellite_properties={
            name: {"collision_radius_m": 1.0} for name in ("active", "derelict")
        },
        debris_area_m2=np.pi * np.array([0.05, 0.3, 0.5]) ** 2,
    )
    entities = [("active", 0, 0, 0), ("derelict", 0, 0, 0)] + [
        ("debris", 0, length_bin, 0) for length_bin in range(3)
    ]
    if reverse:
        entities.reverse()
    channels, coefficients = module.get_collision_channels(state, entities, 0)
    for (i, j), coefficient in zip(channels, coefficients):
        a, b = entities[i], entities[j]
        radius_a = module.get_collision_radius(state, a)
        radius_b = module.get_collision_radius(state, b)
        unmitigated = np.pi * (radius_a + radius_b) ** 2 * 10000.0 / 1e18
        expected = 1.0
        if avoidance and a[0] == b[0] == "active":
            expected = 0.0
        elif avoidance and "active" in (a[0], b[0]):
            secondary = b if a[0] == "active" else a
            # Source Eq. 2: 10 cm, 60 cm, 1 m diameters; 2 m intact derelict.
            expected = (
                [0.9980925327, 0.505, 0.0166259224][secondary[2]]
                if secondary[0] == "debris"
                else 0.0100000249
            )
        assert coefficient / unmitigated == pytest.approx(expected, abs=1e-9)
    cached_channels, cached_coefficients = module.get_collision_channels(
        state, entities, 0
    )
    assert cached_channels is channels
    assert cached_coefficients is coefficients
