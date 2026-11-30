"""Unit tests for launch, retirement, and PMD behavior.

These tests exercise SourceSinkModule through the public SimulationState API.
They use small synthetic histograms so they do not depend on a local SATCAT CSV.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from tools.core.randomness import RandomStreams
from tools.core.state import SimulationState
from tools.sourcesink.sourcesink import SourceSinkModule


SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


def make_state(
    *,
    shells=3,
    age_bins=5,
    dt=SECONDS_PER_YEAR / 12,
    time=0.0,
    time_bin_width=SECONDS_PER_YEAR,
    active=None,
    derelict=None,
    debris=None,
    seed=42,
):
    """Build a minimal valid SimulationState for source-sink unit tests."""
    active_counts = (
        np.zeros((shells, age_bins), dtype=int)
        if active is None
        else np.array(active, dtype=int)
    )
    derelict_counts = (
        np.zeros((shells, age_bins), dtype=int)
        if derelict is None
        else np.array(derelict, dtype=int)
    )
    debris_counts = (
        np.zeros((shells, 2, 2), dtype=int)
        if debris is None
        else np.array(debris, dtype=int)
    )

    return SimulationState(
        active_counts=active_counts,
        derelict_counts=derelict_counts,
        debris_counts=debris_counts,
        time=time,
        dt=dt,
        time_bin_count=age_bins,
        time_bin_width=time_bin_width,
        shell_edges_m=np.linspace(200_000, 2_000_000, shells + 1),
        relative_speed_m_s=np.full(shells, 10_000.0),
        age_edges=np.arange(age_bins + 1, dtype=float) * time_bin_width,
        length_edges_m=np.array([0.01, 0.1, 1.0]),
        area_to_mass_edges_m2_per_kg=np.array([0.01, 0.1, 1.0]),
        satellite_properties={
            "active": {
                "mass_kg": 100.0,
                "collision_radius_m": 2.0,
                "drag_area_m2": 10.0,
                "drag_coefficient": 2.2,
            },
            "derelict": {
                "mass_kg": 100.0,
                "collision_radius_m": 2.0,
                "drag_area_m2": 10.0,
                "drag_coefficient": 2.2,
            },
        },
        atmospheric_density_kg_m3=np.zeros(shells),
        shell_volumes_m3=np.ones(shells),
        debris_area_m2=np.ones(2),
        debris_mass_kg=np.ones((2, 2)),
        random_streams=RandomStreams(seed),
        seed=seed,
        collisionModule=None,
        fragmentationModule=None,
        sourcesinkModule=None,
        atmospherModule=None,
        recorderModule=None,
    )


def make_module(
    *,
    launch_rates=0.0,
    lifetime=None,
    pmd=None,
):
    return SourceSinkModule(
        SimpleNamespace(
            launch_rates_per_year=launch_rates,
            mean_operational_lifetime_years=lifetime,
            pmd_compliance_fraction=pmd,
        )
    )


def test_launches_add_active_satellites_to_configured_shells():
    shells = 3
    state = make_state(shells=shells, dt=SECONDS_PER_YEAR / 365)
    module = make_module(launch_rates=np.full(shells, 1_000_000.0))

    module.step(state)

    # A high rate makes a zero-launch result vanishingly unlikely, while still
    # testing the module's Poisson launch sampling rather than a mocked RNG.
    assert np.all(state.active_counts[:, 0] > 0)
    assert state.active_counts[:, 1:].sum() == 0
    assert state.derelict_counts.sum() == 0
    assert state.debris_counts.sum() == 0


def test_zero_launch_rate_does_not_add_satellites():
    initial_active = np.array(
        [[0, 4, 2, 0, 0], [1, 3, 0, 0, 0], [2, 0, 0, 0, 0]]
    )
    initial_derelict = np.array(
        [[0, 1, 0, 0, 0], [0, 0, 2, 0, 0], [0, 0, 0, 0, 1]]
    )
    state = make_state(
        active=initial_active,
        derelict=initial_derelict,
        dt=SECONDS_PER_YEAR / 12,
        time_bin_width=SECONDS_PER_YEAR,
    )
    module = make_module(launch_rates=0.0)

    module.step(state)

    # The timestep is shorter than the age-bin width, so this step does not
    # shift the age histograms.
    np.testing.assert_array_equal(state.active_counts, initial_active)
    np.testing.assert_array_equal(state.derelict_counts, initial_derelict)


def test_zero_pmd_compliance_conserves_active_plus_derelict_satellites():
    active = np.zeros((3, 5), dtype=int)
    active[:, 0] = 100
    derelict = np.zeros((3, 5), dtype=int)
    derelict[:, 0] = 7
    state = make_state(
        active=active,
        derelict=derelict,
        dt=SECONDS_PER_YEAR,
        time_bin_width=2 * SECONDS_PER_YEAR,
    )
    module = make_module(
        launch_rates=0.0,
        lifetime=0.01,
        pmd=0.0,
    )
    satellites_before = state.active_counts.sum() + state.derelict_counts.sum()

    module.step(state)

    satellites_after = state.active_counts.sum() + state.derelict_counts.sum()
    assert satellites_after == satellites_before
    assert state.derelict_counts.sum() > derelict.sum()


def test_perfect_pmd_compliance_does_not_create_derelicts():
    active = np.zeros((3, 5), dtype=int)
    active[:, 0] = 100
    derelict = np.zeros((3, 5), dtype=int)
    derelict[:, 0] = 7
    state = make_state(
        active=active,
        derelict=derelict,
        dt=SECONDS_PER_YEAR,
        time_bin_width=2 * SECONDS_PER_YEAR,
    )
    module = make_module(
        launch_rates=0.0,
        lifetime=0.01,
        pmd=1.0,
    )

    module.step(state)

    assert state.derelict_counts.sum() == derelict.sum()
    assert state.active_counts.sum() < active.sum()


def test_satellite_ages_advance_using_state_age_bin_width():
    active = np.zeros((3, 5), dtype=int)
    active[0, 0] = 12
    derelict = np.zeros((3, 5), dtype=int)
    derelict[1, 0] = 5
    state = make_state(
        active=active,
        derelict=derelict,
        dt=SECONDS_PER_YEAR,
        time_bin_width=SECONDS_PER_YEAR,
    )
    module = make_module(launch_rates=0.0)

    module.step(state)

    assert state.active_counts[0, 0] == 0
    assert state.active_counts[0, 1] == 12
    assert state.derelict_counts[1, 0] == 0
    assert state.derelict_counts[1, 1] == 5


def test_launch_rate_array_must_match_number_of_shells():
    state = make_state(shells=3)
    module = make_module(launch_rates=np.array([1.0, 2.0]))

    with pytest.raises(ValueError, match="one entry for each"):
        module.step(state)
