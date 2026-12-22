from collections import Counter
from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_fragmentation import make_state
from tools.reference.config import collision_config_opt
from tools.reference.collision_opt import CollisionModule as OriginalCollision
from tools.reference.collision_opt_2 import CollisionModule


@pytest.mark.parametrize("active_avoidance", [0.0, 1.0])
@pytest.mark.parametrize("debris_debris", [False, True])
def test_grouped_rates_equal_sum_of_individual_bin_rates(
    active_avoidance, debris_debris
):
    state = make_state()
    state.debris_counts[1] = np.random.default_rng(440).integers(
        0, 500, state.debris_counts[1].shape
    )
    config = SimpleNamespace(
        **{k: v for k, v in vars(collision_config_opt).items() if not k.startswith("_")}
    )
    config.active_active_avoidance = active_avoidance
    config.debris_debris = debris_debris
    expected = Counter()
    actual = {}
    for module, grouped in (
        (OriginalCollision(config), False),
        (CollisionModule(config), True),
    ):
        entities, counts = module.get_shell_entities(state, 1)
        channels, coefficients = module.get_collision_channels(state, entities, 1)
        rates = module.get_collision_rates(channels, coefficients, counts)
        for (i, j), rate in zip(channels, rates):
            key = tuple(sorted((entities[i][:3], entities[j][:3])))
            if grouped:
                actual[key] = rate
            else:
                expected[key] += rate
    assert actual == pytest.approx(dict(expected), rel=1e-12, abs=1e-30)


def test_area_mass_selection_is_without_replacement_and_preserves_counts():
    state = make_state()
    state.active_counts[:] = state.derelict_counts[:] = state.debris_counts[:] = 0
    state.debris_counts[1, 0, [2, 5]] = [3, 7]
    state.dt = 1e30
    before = state.debris_counts.copy()
    module = CollisionModule(collision_config_opt)
    rng = np.random.default_rng(440)
    first_pairs = Counter()
    for _ in range(5000):
        collisions = module.sample_shell_collisions(state, 1, rng)
        first = next(iter(collisions))
        first_pairs[tuple(entity[3] for entity in first)] += 1
        consumed = Counter()
        for pair, number in collisions.items():
            for entity in pair:
                consumed[entity[3]] += number
        assert consumed == {2: 3, 5: 7}
    # The first pair has C(3,2), 3*7, or C(7,2) equally likely object pairs.
    observed = [first_pairs[pair] / 5000 for pair in ((2, 2), (2, 5), (5, 5))]
    np.testing.assert_allclose(observed, np.array([3, 21, 21]) / 45, atol=0.025)
    np.testing.assert_array_equal(state.debris_counts, before)


def test_step_preserves_inventories_avoidance_and_collision_handoff():
    state = make_state()
    state.dt = 1e30
    state.collisions_this_step[(("active", 0, 0, 0), ("active", 0, 0, 0))] = 999
    module = CollisionModule(collision_config_opt)
    entities, counts = OriginalCollision(collision_config_opt).get_shell_entities(
        state, 1
    )
    before = dict(zip(entities, counts))
    populations = [
        state.active_counts.copy(),
        state.derelict_counts.copy(),
        state.debris_counts.copy(),
    ]
    module.step(state)
    consumed = Counter()
    for pair, number in state.collisions_this_step.items():
        assert tuple(sorted(pair)) == pair
        assert not all(entity[0] == "active" for entity in pair)
        for entity in pair:
            consumed[entity] += number
    assert consumed
    assert all(number <= before[entity] for entity, number in consumed.items())
    for before_counts, after in zip(
        populations, (state.active_counts, state.derelict_counts, state.debris_counts)
    ):
        np.testing.assert_array_equal(before_counts, after)


def test_empty_shell_and_disabled_channels():
    state = make_state()
    config = SimpleNamespace(**vars(collision_config_opt))
    for category in (
        "active_active",
        "active_derelict",
        "active_debris",
        "derelict_derelict",
        "derelict_debris",
        "debris_debris",
    ):
        setattr(config, category, False)
    module = CollisionModule(config)
    module.step(state)
    assert state.collisions_this_step == {}
