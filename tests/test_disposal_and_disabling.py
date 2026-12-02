from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_fragmentation import make_state
from tools.atmosphere.atmosphere import AtmosphereModule
from tools.atmosphere.config import default_config as atmosphere_config
from tools.sourcesink.sourcesink import SourceSinkModule
from tools.test_tools.fragmentation_opt_3 import FragmentationModule

YEAR = 365.25 * 86400


def disposal_model(compliance, lifetime=2):
    return SourceSinkModule(
        SimpleNamespace(
            launch_rates_per_year=0,
            operational_lifetime_years=lifetime,
            pmd_compliance_fraction=compliance,
        )
    )


def test_retirement_uses_only_mature_ages_and_their_actual_mass():
    state = make_state()
    state.age_edges = np.arange(5) * YEAR
    state.time_bin_width = YEAR
    state.dt = 0
    young_counts = state.active_counts[:, :2].copy()
    old_mass = state.active_total_mass_kg[:, 2:].sum()
    before = sum(
        getattr(state, name + "_total_mass_kg").sum()
        for name in ("active", "derelict", "debris")
    )
    disposal_model(1).step(state)
    np.testing.assert_array_equal(state.active_counts[:, :2], young_counts)
    assert state.active_counts[:, 2:].sum() == 0
    after = sum(
        getattr(state, name + "_total_mass_kg").sum()
        for name in ("active", "derelict", "debris")
    )
    assert before - after == pytest.approx(old_mass)


def test_failed_retirement_preserves_age_and_does_not_retry_derelicts():
    state = make_state()
    state.age_edges = np.arange(5) * YEAR
    state.time_bin_width = YEAR
    state.dt = 0
    old_active = state.active_counts[:, 2:].copy()
    old_derelict = state.derelict_counts.copy()
    module = disposal_model(0)
    module.step(state)
    np.testing.assert_array_equal(
        state.derelict_counts[:, 2:], old_derelict[:, 2:] + old_active
    )
    np.testing.assert_array_equal(state.derelict_counts[:, :2], old_derelict[:, :2])
    # A later policy change must not dispose of failed PMD or legacy derelicts.
    before = state.derelict_counts.copy()
    module.pmd_compliance_fraction = 1
    module.step(state)
    np.testing.assert_array_equal(state.derelict_counts, before)


def test_derelicts_still_deorbit_through_passive_atmospheric_decay():
    state = make_state()
    state.dt = 1e30
    module = AtmosphereModule(atmosphere_config)
    module.step(state)
    assert state.derelict_counts[0].sum() == 20
    module.step(state)
    assert state.derelict_counts.sum() == 0


def test_retirement_follows_age_bin_crossing():
    state = make_state()
    state.age_edges = np.arange(5) * YEAR
    state.time_bin_width = YEAR
    state.time = 0.9 * YEAR
    state.dt = 0.2 * YEAR
    youngest = state.active_counts[1, 0]
    disposal_model(1).step(state)
    assert state.active_counts[1, 1] == youngest
    assert state.active_counts[:, 2:].sum() == 0


@pytest.mark.parametrize(
    "length, expected",
    [
        (0.001, 0.0001),
        (0.01, 0.1),
        (0.1, 1),
        (np.sqrt(0.001 * 0.01), np.sqrt(0.0001 * 0.1)),
        (1.0, 1),
    ],
)
def test_disabling_matches_nasa_anchors_and_declared_log_interpolation(
    length, expected
):
    state = make_state()
    state.length_edges_m = np.array([length / np.sqrt(2), length * np.sqrt(2)])
    module = FragmentationModule({"size_dependent_disabling": True})
    assert module.disabling_probability(state, ("debris", 1, 0, 0)) == pytest.approx(
        expected
    )


def test_size_dependent_disabling_is_used_for_noncatastrophic_impacts():
    state = make_state()
    state.active_counts[:] = state.derelict_counts[:] = 0
    state.active_counts[1, 0] = 100000
    state.active_total_mass_kg[:] = state.active_counts * 500
    state.derelict_total_mass_kg[:] = 0
    state.length_edges_m = np.array([0.001, 0.01])
    module = FragmentationModule({"size_dependent_disabling": True})
    summary = module.new_tally(state)
    module.crater_target(
        state,
        ("active", 1, 0, 0),
        ("debris", 1, 0, 0),
        500,
        0,
        100000,
        state.rng("fragmentation"),
        np.zeros_like(state.debris_counts),
        summary,
    )
    expected = 100000 * np.sqrt(0.0001 * 0.1)
    assert abs(summary["disabled_satellites"] - expected) < 6 * np.sqrt(expected)
    assert state.active_counts.sum() + state.derelict_counts.sum() == 100000
