from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_fragmentation import make_state
from tools.fragmentation.fragmentation import FragmentationModule


def total_mass(state):
    return sum(
        getattr(state, population + "_total_mass_kg").sum()
        for population in ("active", "derelict", "debris")
    )


@pytest.mark.parametrize(
    "population,disable", [("active", 0), ("active", 1), ("derelict", 0)]
)
def test_repeated_cratering_debits_actual_ejecta_and_preserves_nonnegative_mass(
    population, disable
):
    state = make_state(seed=71)
    for name in ("active", "derelict"):
        getattr(state, name + "_counts")[:] = 0
        getattr(state, name + "_total_mass_kg")[:] = 0
    getattr(state, population + "_counts")[1, 0] = 3
    getattr(state, population + "_total_mass_kg")[1, 0] = 15.0
    model = FragmentationModule(
        SimpleNamespace(
            disable_probability_active=disable, size_dependent_disabling=False
        )
    )
    target = (population, 1, 0, 0)
    projectile = ("debris", 1, 0, 4)
    for _ in range(3):
        before = total_mass(state)
        state.collisions_this_step = {tuple(sorted((target, projectile))): 1}
        model.step(state)
        tally = model.last_step
        assert tally["noncatastrophic_events"] == 1
        # Cratering is already included in mass_removed_kg; do not subtract twice.
        ledger_delta = (
            tally["fragment_mass_added_kg"]
            + tally["remnant_mass_added_kg"]
            - tally["mass_removed_kg"]
        )
        assert total_mass(state) - before == pytest.approx(ledger_delta, abs=1e-10)
        assert total_mass(state) == pytest.approx(before, abs=1e-10)
        for name in ("active", "derelict", "debris"):
            assert np.all(getattr(state, name + "_counts") >= 0)
            assert np.all(getattr(state, name + "_total_mass_kg") >= 0)


def test_catastrophic_budget_uses_eroded_parent_masses_and_reports_realized_mass():
    state = make_state(seed=81)
    for name in ("active", "derelict", "debris"):
        getattr(state, name + "_counts")[:] = 0
        getattr(state, name + "_total_mass_kg")[:] = 0
    state.active_counts[1, 0] = 1
    state.active_total_mass_kg[1, 0] = 5.0
    state.derelict_counts[1, 0] = 1
    state.derelict_total_mass_kg[1, 0] = 7.0
    state.collisions_this_step = {(("active", 1, 0, 0), ("derelict", 1, 0, 0)): 1}
    before = total_mass(state)
    model = FragmentationModule({})
    model.step(state)
    tally = model.last_step
    assert tally["catastrophic_events"] == 1
    assert tally["mass_removed_kg"] == pytest.approx(12.0)
    assert total_mass(state) - before == pytest.approx(
        tally["fragment_mass_added_kg"] - tally["mass_removed_kg"], abs=1e-10
    )
    # The inherited discrete cloud correction conserves mass in expectation,
    # rather than forcing a single realization to contain exactly 12 kg.
    assert state.active_counts.sum() == state.derelict_counts.sum() == 0
