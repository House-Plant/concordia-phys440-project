
import numpy as np

from tools.atmosphere import AtmosphereModule
from tools.atmosphere.config import default_config as config
from tools.core.randomness import RandomStreams
from tools.core.state import SimulationState


def make_state(seed=42, dt=30 * 86400):

    # Synthetic data for testing the atmospheric model.
    props = {
        "mass_kg": 500.,
        "drag_area_m2": 4.,
        "drag_coefficient": 2.2,
        "collision_radius_m": 1.}

    return SimulationState(
        active_counts=np.full((3, 2), 1000, dtype=int),
        derelict_counts=np.full((3, 2), 1000, dtype=int),
        debris_counts=np.full((3, 2, 2), 1000, dtype=int),

        time=0.,
        dt=dt,
        random_streams=RandomStreams(seed),

        time_bin_count=2,
        time_bin_width=dt,

        shell_edges_m=np.array(
            [300e3, 350e3, 400e3, 450e3]
        ),

        relative_speed_m_s=np.full(3, 10000.),

        age_edges=np.array([0., dt, 2 * dt]),

        length_edges_m=np.array([.001, .01, .1]),

        area_to_mass_edges_m2_per_kg=np.array(
            [.01, .1, 1.]
        ),

        satellite_properties={
            "active": props.copy(),
            "derelict": props.copy()
        },

        atmospheric_density_kg_m3=np.array(
            [2e-11, 8e-12, 3e-12]
        ),

        shell_volumes_m3=np.full(3, 1e19),

        debris_area_m2=np.array([1e-5, 1e-3]),

        debris_mass_kg=np.array([
            [2e-4, 2e-5],
            [.02, .002]
        ]),

        collisionModule=None,
        fragmentationModule=None,
        sourcesinkModule=None,
        atmospherModule=None,
        recorderModule=None,)


def populations(state):

    return (
        state.active_counts,
        state.derelict_counts,
        state.debris_counts)


def test_decay_physics():

    model = AtmosphereModule(config)
    p = model.transition_probability

    # Decay should be faster at lower altitudes.
    assert p(350e3, 1e-11, .01, 2.2, 50e3, 86400) > p(550e3, 1e-13, .01, 2.2, 50e3, 86400)

    # Higher area-to-mass ratio should increase decay.
    assert p(350e3, 1e-11, .1, 2.2, 50e3, 86400) > p(350e3, 1e-11, .01, 2.2, 50e3, 86400)

    # No atmospheric density means no decay.
    assert p(350e3, 0., .01, 2.2, 50e3, 86400) == 0


def test_conservation_and_reproducibility():

    a, b = make_state(), make_state()

    before = sum(x.sum() for x in populations(a))

    model = AtmosphereModule(config)

    model.step(a)

    assert (
        before - sum(x.sum() for x in populations(a))
        == model.removed_this_step)

    model.step(b)

    for x, y in zip(populations(a), populations(b)):

        np.testing.assert_array_equal(x, y)

        assert np.all(x >= 0)


def test_single_shell_transfer_and_bin_preservation():

    state = make_state(dt=1e12)

    before = [x.copy() for x in populations(state)]

    model = AtmosphereModule(config)

    model.step(state)

    for old, new in zip(before, populations(state)):

        np.testing.assert_array_equal(
            new[:-1], old[1:])

        assert np.all(new[-1] == 0)

    assert model.removed_this_step == sum(
        x[0].sum() for x in before)


def test_zero_timestep():

    state = make_state(dt=0)

    before = [x.copy() for x in populations(state)]

    model = AtmosphereModule(config)

    model.step(state)

    for old, new in zip(before, populations(state)):

        np.testing.assert_array_equal(old, new)

    assert model.removed_this_step == 0
