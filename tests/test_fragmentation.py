"""Tests for the fragmentation module.

Run from the project root:  python -m pytest -q tests/test_fragmentation.py
"""

from pathlib import Path

import numpy as np
from scipy.optimize import curve_fit

from tools.core.randomness import RandomStreams
from tools.core.state import SimulationState
from tools.fragmentation.fragmentation import FragmentationModule

# Path to the default config, from the project root (this file is in tests/)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = (
    PROJECT_ROOT / "src" / "tools" / "fragmentation" / "config" / "default_config.py"
)


def make_state():
    # Shells: 3 shells, 50 km thick, starting at 500 km
    earth_radius = 6371e3
    shell_edges = np.array([500e3, 550e3, 600e3, 650e3])
    radii = earth_radius + shell_edges
    shell_volumes = 4.0 / 3.0 * np.pi * (radii[1:] ** 3 - radii[:-1] ** 3)

    # Debris bins: 1 cm to 10 m in length, 1e-3 to 10 m^2/kg in area-to-mass
    length_edges = np.geomspace(0.01, 10.0, 13)
    area_to_mass_edges = np.geomspace(1e-3, 10.0, 9)

    # Representative values: geometric bin centres
    length_centres = np.sqrt(length_edges[:-1] * length_edges[1:])
    area_to_mass_centres = np.sqrt(area_to_mass_edges[:-1] * area_to_mass_edges[1:])

    # NASA SBM average cross-sectional area for L >= 1.67 mm
    debris_area = 0.556945 * length_centres**2.0047077
    debris_mass = debris_area[:, None] / area_to_mass_centres[None, :]

    satellite = {
        "mass_kg": 500.0,
        "collision_radius_m": 2.0,
        "drag_area_m2": 4.0,
        "drag_coefficient": 2.2,
    }

    active = np.zeros((3, 4), dtype=int)
    active[1] = [10, 10, 10, 10]
    derelict = np.zeros((3, 4), dtype=int)
    derelict[1] = [5, 5, 5, 5]
    debris = np.zeros((3, 12, 8), dtype=int)
    debris[1, 0, 4] = 1000

    return SimulationState(
        active_counts=active,
        derelict_counts=derelict,
        debris_counts=debris,
        dt=30 * 86400.0,
        time_bin_count=2400,
        time_bin_width=30 * 86400.0,
        shell_edges_m=shell_edges,
        relative_speed_m_s=np.full(3, 10000.0),
        age_edges=np.array([0.0, 1.0, 2.0, 3.0, 4.0]) * 3.15e7,
        length_edges_m=length_edges,
        area_to_mass_edges_m2_per_kg=area_to_mass_edges,
        satellite_properties={"active": dict(satellite), "derelict": dict(satellite)},
        atmospheric_density_kg_m3=np.array([1e-12, 5e-13, 2e-13]),
        shell_volumes_m3=shell_volumes,
        debris_area_m2=debris_area,
        debris_mass_kg=debris_mass,
        random_streams=RandomStreams(seed=1),
        collisionModule=None,
        fragmentationModule=None,
        sourcesinkModule=None,
        atmospherModule=None,
        recorderModule=None,
    )


def test_catastrophic_satellite_collision():
    state = make_state()
    module = FragmentationModule(CONFIG_PATH)
    state.collisions_this_step[(("active", 1, 0, 0), ("derelict", 1, 0, 0))] = 1

    module.step(state)

    # Both satellites destroyed, fragments added only in shell 1
    assert state.active_counts[1].sum() == 39
    assert state.derelict_counts[1].sum() == 19
    assert module.last_step["catastrophic_events"] == 1
    assert state.debris_counts[0].sum() == 0
    assert state.debris_counts[2].sum() == 0
    assert module.last_step["fragments_added_per_shell"][1] > 1000

    # Fragment mass never exceeds the 1000 kg of the two satellites
    new = state.debris_counts[1].copy()
    new[0, 4] -= 1000
    assert (new * state.debris_mass_kg).sum() <= 1000.0


def test_noncatastrophic_hit_disables_active_satellite():
    state = make_state()
    module = FragmentationModule({})

    # 1 cm debris: tiny mass, E* far below 40 J/g, so non-catastrophic
    state.collisions_this_step[(("active", 1, 0, 0), ("debris", 1, 0, 4))] = 3
    module.step(state)

    assert module.last_step["noncatastrophic_events"] == 3
    assert state.active_counts[1].sum() == 37
    assert state.derelict_counts[1].sum() == 23
    assert (
        state.debris_counts[1, 0, 4]
        <= 1000 - 3 + module.last_step["fragments_added_per_shell"][1]
    )


def test_events_skipped_when_objects_run_out():
    state = make_state()
    state.derelict_counts[1] = [1, 0, 0, 0]
    module = FragmentationModule({})
    state.collisions_this_step[(("derelict", 1, 0, 0), ("derelict", 1, 0, 0))] = 1

    # Only one derelict, so a derelict-derelict collision cannot happen
    module.step(state)
    assert module.last_step["skipped_events"] == 1
    assert state.derelict_counts[1].sum() == 1


def test_area_to_mass_rows_are_probabilities():
    state = make_state()
    module = FragmentationModule({})
    module.step(state)
    rows = module.area_to_mass_probabilities.sum(axis=1)
    assert np.allclose(rows, 1.0)


def test_power_law_exponent():
    module = FragmentationModule({})
    rng = np.random.default_rng(0)
    lengths = module.generate_fragment_length(500.0, 500.0, 0.01, 1.0, rng)

    # Cumulative number N(>= L) on a grid of thresholds
    thresholds = np.geomspace(0.01, 0.3, 15)
    cumulative = np.array([np.sum(lengths >= L) for L in thresholds])

    # Fit ln N = ln a + b ln L  (eq. 11 of the checkpoint)
    def line(x, ln_a, b):
        return ln_a + b * x

    params, cov = curve_fit(line, np.log(thresholds), np.log(cumulative))
    slope = params[1]
    print("fitted exponent:", slope, "+/-", np.sqrt(cov[1, 1]))

    # Truncation at 1 m bends the curve slightly near the top, so allow a small tolerance
    assert abs(slope - (-1.71)) < 0.05
