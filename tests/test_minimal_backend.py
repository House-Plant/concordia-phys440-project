"""Verify the minimal backends against the unchanged reference/production code."""

import copy
from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_acceleration import assert_state_equal
from tests.test_fragmentation import make_state
from tools.acceleration.collision import CollisionModule as FastCollision
from tools.acceleration.fragmentation import FragmentationModule as FastFragmentation
from tools.collision.minimal import CollisionModule
from tools.fragmentation.minimal import FragmentationModule
from tools.test_tools import collision_config_opt, fragmentation_config_opt
from tools.test_tools.collision_opt_2 import CollisionModule as ReferenceCollision
from tools.test_tools.fragmentation_opt_3 import FragmentationModule as ReferenceFragmentation


def settings(module, **overrides):
    values = {k: v for k, v in vars(module).items() if not k.startswith("_")}
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("mode", ["python", "compiled", "hybrid"])
def test_collision_preserves_selected_sampler(mode):
    original = make_state(seed=55)
    original.debris_counts[:] = 100_000
    original.debris_total_mass_kg[:] = original.debris_counts * original.debris_mass_kg
    original.dt = 62_500
    other = copy.deepcopy(original)
    cfg = settings(
        collision_config_opt, sampling=mode, hybrid=mode == "hybrid",
        group_area_to_mass_bins=True, reuse_surviving_targets=mode == "hybrid",
        leap_epsilon=0.005, bulk_minimum=32,
    )
    for state in (original, other):
        state.fragmentationModule = ReferenceFragmentation({})
    expected = ReferenceCollision(cfg) if mode == "python" else FastCollision(cfg)
    candidate = CollisionModule(cfg)
    expected.step(original)
    candidate.step(other)
    assert list(original.collisions_this_step.items()) == list(other.collisions_this_step.items())
    assert getattr(expected, "bulk_events", 0) == getattr(candidate, "bulk_events", 0)
    assert_state_equal(original, other)


@pytest.mark.parametrize("mode,cdf", [("python", False), ("compiled", True)])
def test_original_fragmentation_pair_loop_is_preserved(mode, cdf):
    original = make_state(seed=55)
    original.collisions_this_step = {
        (("active", 1, 0, 0), ("debris", 1, 0, 4)): 3,
        (("active", 1, 0, 0), ("derelict", 1, 0, 0)): 2,
    }
    other = copy.deepcopy(original)
    cfg = settings(fragmentation_config_opt, sampling=mode, cdf_tables=cdf, hybrid=False, parallel_shells=0)
    expected = ReferenceFragmentation(cfg)
    if mode == "compiled":
        # Same cloud sampler, original classification and bookkeeping.
        class Oracle(ReferenceFragmentation):
            sample_breakups = FastFragmentation.sample_breakups

        expected = Oracle(cfg)
    candidate = FragmentationModule(cfg)
    expected.step(original)
    candidate.step(other)
    assert_state_equal(original, other)
    for key in ("catastrophic_events", "noncatastrophic_events", "disabled_satellites",
                "fragments_added", "fragments_removed_for_mass", "large_fragments_added"):
        assert expected.last_step[key] == candidate.last_step[key]


def test_bulk_uses_aggregate_only_for_eligible_pairs(monkeypatch):
    import tools.fragmentation.breakup_sampling as sampling

    state = make_state()
    cfg = settings(fragmentation_config_opt, sampling="bulk", bulk_minimum=128, bulk_mass_limit_kg=10.0)
    model = FragmentationModule(cfg)
    model.build_area_to_mass_table(state)
    cap = float(state.length_edges_m[1])
    calls = []

    def grid(model, state):
        model._lengths = np.array([cap])
        model._parent_index = {cap: 0}
        model._responses = (None, None, None, -1408, 64)

    def aggregate(events, mass, parent, *args):
        calls.append((events, mass, parent))
        result = np.zeros(state.debris_mass_kg.size + 2, dtype=np.int64)
        result[0] = 42
        return result

    monkeypatch.setattr(sampling, "_response_grid", grid)
    monkeypatch.setattr(sampling, "aggregate_response", aggregate)
    tally = model.new_tally(state)
    result = model.sample_breakups(
        state, 0.001, 0.001, 128, cap, cap, state.rng("fragmentation"), tally, allow_bulk=True,
    )
    assert result.sum() == 42
    assert tally["bulk_breakups"] == 128
    assert calls == [(128, 0.001, 0)]
    model.sample_breakups(
        state, 0.001, 0.001, 128, cap, cap, state.rng("fragmentation"), tally, allow_bulk=False,
    )
    assert len(calls) == 1


@pytest.mark.parametrize("mode,cdf", [("python", False), ("compiled", False), ("compiled", True)])
def test_scalar_bookkeeping_keeps_original_pair_results(mode, cdf):
    original = make_state(seed=77)
    original.debris_counts[1, 0, 4] = 2000
    original.debris_total_mass_kg[:] = original.debris_counts * original.debris_mass_kg
    original.collisions_this_step = {
        (("active", 1, 0, 0), ("debris", 1, 0, 4)): 9,
        (("debris", 1, 0, 4), ("debris", 1, 0, 4)): 20,
        (("derelict", 1, 0, 0), ("debris", 1, 0, 4)): 12,
        (("active", 1, 0, 0), ("derelict", 1, 0, 0)): 2,
    }
    other = copy.deepcopy(original)
    reference = FragmentationModule(settings(fragmentation_config_opt, sampling=mode, cdf_tables=cdf, scalar_bookkeeping=False))
    candidate = FragmentationModule(settings(fragmentation_config_opt, sampling=mode, cdf_tables=cdf, scalar_bookkeeping=True))
    reference.step(original)
    candidate.step(other)
    assert_state_equal(original, other)
    for key in reference.last_step:
        if key != "fragmentation_time_s":
            np.testing.assert_equal(reference.last_step[key], candidate.last_step[key])


def test_reuse_pair_counts_keeps_seeded_fragmentation_results():
    original = make_state(seed=77)
    original.debris_counts[1, 0, 4] = 2000
    original.debris_total_mass_kg[:] = original.debris_counts * original.debris_mass_kg
    original.collisions_this_step = {
        (("active", 1, 0, 0), ("debris", 1, 0, 4)): 9,
        (("debris", 1, 0, 4), ("debris", 1, 0, 4)): 20,
        (("derelict", 1, 0, 0), ("debris", 1, 0, 4)): 12,
        (("active", 1, 0, 0), ("derelict", 1, 0, 0)): 2,
    }
    other = copy.deepcopy(original)
    a = FragmentationModule(settings(fragmentation_config_opt, sampling="compiled", cdf_tables=True, scalar_bookkeeping=True, cached_pairs=False))
    b = FragmentationModule(settings(fragmentation_config_opt, sampling="compiled", cdf_tables=True, scalar_bookkeeping=True, cached_pairs=True))
    a.step(original)
    b.step(other)
    assert_state_equal(original, other)
    for key in a.last_step:
        if key != "fragmentation_time_s":
            np.testing.assert_equal(a.last_step[key], b.last_step[key])


def test_low_rate_adaptive_hybrid_is_grouped_ssa():
    first = make_state(seed=51)
    first.dt = 62_500
    second = copy.deepcopy(first)
    for state in (first, second):
        state.fragmentationModule = ReferenceFragmentation({})
    common = dict(reuse_surviving_targets=True, bulk_minimum=32)
    a = CollisionModule(settings(collision_config_opt, sampling="compiled", **common))
    b = CollisionModule(settings(collision_config_opt, sampling="hybrid", adaptive_hybrid=True, **common))
    a.step(first)
    b.step(second)
    assert first.collisions_this_step == second.collisions_this_step
    assert getattr(b, "bulk_events", 0) == 0
