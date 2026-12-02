from dataclasses import replace

import numpy as np
import pytest

from tools.atmosphere import AtmosphereModule
from tools.atmosphere.config import default_config as atmosphere_config
from tools.core.randomness import RandomStreams
from tools.core.state import SimulationState


@pytest.fixture
def state():
    satellite = {
        "mass_kg": 500.0,
        "collision_radius_m": 1.0,
        "drag_area_m2": 4.0,
        "drag_coefficient": 2.2,
    }
    return SimulationState(
        active_counts=np.array([[2, 3], [4, 0]]),
        derelict_counts=np.array([[1, 0], [0, 2]]),
        debris_counts=np.array([[[4, 0]], [[2, 0]]]),
        active_total_mass_kg=np.array([[20.0, 90.0], [2000.0, 0.0]]),
        derelict_total_mass_kg=np.array([[40.0, 0.0], [0.0, 140.0]]),
        debris_total_mass_kg=np.array([[[0.08, 0.0]], [[0.06, 0.0]]]),
        time_bin_count=2,
        time_bin_width=10.0,
        shell_edges_m=np.array([200e3, 250e3, 300e3]),
        relative_speed_m_s=np.full(2, 10000.0),
        age_edges=np.array([0.0, 10.0, 20.0]),
        length_edges_m=np.array([0.01, 0.1]),
        area_to_mass_edges_m2_per_kg=np.array([0.01, 0.1, 1.0]),
        satellite_properties={"active": satellite, "derelict": satellite.copy()},
        atmospheric_density_kg_m3=np.full(2, 1e-11),
        shell_volumes_m3=np.full(2, 1e19),
        debris_area_m2=np.array([0.001]),
        debris_mass_kg=np.array([[0.01, 0.001]]),
        random_streams=RandomStreams(42),
        collisionModule=None,
        fragmentationModule=None,
        sourcesinkModule=None,
        atmospherModule=None,
        recorderModule=None,
    )


def total_mass(state):
    return sum(
        array.sum()
        for array in (
            state.active_total_mass_kg,
            state.derelict_total_mass_kg,
            state.debris_total_mass_kg,
        )
    )


def test_initialization_and_mass_getters(state):
    initialized = replace(
        state,
        active_total_mass_kg=None,
        derelict_total_mass_kg=None,
        debris_total_mass_kg=None,
    )
    entities = [("active", 0, 0, 0), ("derelict", 1, 0, 0), ("debris", 0, 0, 0)]
    np.testing.assert_allclose(
        initialized.get_entity_total_mass_kg(entities), [2500.0, 1000.0, 0.04]
    )
    np.testing.assert_allclose(state.get_entity_mean_mass_kg(entities), [22, 70, 0.02])
    assert state.get_entity_mean_mass_kg([("debris", 0, 0, 1)])[0] == 0


def test_additions_preserve_supplied_mass_and_launch_reference_mass(state):
    before = total_mass(state)
    state.add_entities(
        [(("debris", 0, 0, 0), 2), (("active", 0, 0, 0), 1)],
        random_generator=state.rng("source_sink"),
        total_masses_kg=[0.03, 400.0],
    )
    assert state.debris_counts[0, 0, 0] == 6
    assert state.debris_total_mass_kg[0, 0, 0] == pytest.approx(0.11)
    assert state.active_counts[0, 0] == 3
    assert state.active_total_mass_kg[0, 0] == 420.0
    state.add_satelites_new([(("active", 1, 0, 0), 2)])
    state.add_entities([(("debris", 0, 0, 1), 3)])
    assert total_mass(state) - before == pytest.approx(1400.033)


def test_removals_return_age_and_cell_specific_masses(state):
    before = total_mass(state)
    removed = state.remove_entities([(("debris", 0, 0, 0), 2)])
    satellite_removed = state.remove_satelites([(("active", 0, 0, 0), 2)], ages=[1])
    np.testing.assert_allclose(removed, [0.04])
    np.testing.assert_allclose(satellite_removed, [60.0])
    assert total_mass(state) + removed.sum() + satellite_removed.sum() == pytest.approx(
        before
    )
    state.remove_entities([(("debris", 0, 0, 0), 2)])
    assert state.debris_total_mass_kg[0, 0, 0] == 0
    assert state.remove_entities([(("debris", 0, 0, 0), 0)])[0] == 0


def test_random_satellite_removal_uses_the_same_age_selection_for_mass(state):
    counts = state.active_counts[0].copy()
    masses = state.active_total_mass_kg[0].copy()
    removed = state.remove_entities(
        [(("active", 0, 0, 0), 4)], random_generator=state.rng("fragmentation")
    )
    selected = counts - state.active_counts[0]
    expected_mass = selected * np.array([10.0, 30.0])
    np.testing.assert_allclose(state.active_total_mass_kg[0], masses - expected_mass)
    assert removed[0] == expected_mass.sum()
    removed = state.remove_entities(
        [(("active", 0, 0, 0), 1)], random_generator=state.rng("fragmentation")
    )
    assert not state.active_counts[0].any()
    assert not state.active_total_mass_kg[0].any()


def test_shell_transfers_and_status_changes_conserve_mass(state):
    before = total_mass(state)
    state.transfer_entities_shell([(("debris", 0, 0, 0), 2)], [1])
    state.transfer_entities_shell([(("active", 0, 0, 0), 1)], [1], ages=[1])
    state.derelict_satelites_active([(("active", 0, 0, 0), 2)], ages=[1])
    assert total_mass(state) == pytest.approx(before)
    assert state.debris_total_mass_kg[1, 0, 0] == pytest.approx(0.10)
    assert state.active_total_mass_kg[1, 1] == 30.0
    assert state.derelict_total_mass_kg[0, 1] == 60.0
    assert state.active_counts[0, 1] == 0
    assert state.active_total_mass_kg[0, 1] == 0


def test_aging_moves_mass_with_counts_and_merges_the_oldest_bin(state):
    before = total_mass(state)
    state.dt = 20.0
    state.advance_ages_satelites()
    np.testing.assert_array_equal(state.active_counts, [[0, 5], [0, 4]])
    np.testing.assert_array_equal(state.active_total_mass_kg, [[0, 110], [0, 2000]])
    np.testing.assert_array_equal(state.derelict_total_mass_kg, [[0, 40], [0, 140]])
    assert total_mass(state) == pytest.approx(before)


def test_atmospheric_transfers_carry_evolving_mass(state):
    state.dt = 1e12
    masses = (
        state.active_total_mass_kg,
        state.derelict_total_mass_kg,
        state.debris_total_mass_kg,
    )
    before = [array.copy() for array in masses]
    AtmosphereModule(atmosphere_config).step(state)
    for old, new in zip(before, masses):
        np.testing.assert_allclose(new[0], old[1])
        assert not new[1].any()
