"""Differential checks against the retained numerical and bookkeeping rules."""

import copy
from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_fragmentation import make_state
from tools.acceleration.atmosphere import AtmosphereModule as FastAtmosphere
from tools.acceleration.collision import CollisionModule as FastCollision
from tools.acceleration.fragmentation import FragmentationModule as FastFragmentation
from tools.acceleration.kernels import balance_cloud, grouped_collisions
from tools.atmosphere.atmosphere import AtmosphereModule as OriginalAtmosphere
from tools.atmosphere.config import default_config as atmosphere_config
from tools.test_tools import collision_config_opt
from tools.test_tools.collision_config_opt import active_active
from tools.test_tools.collision_opt import CollisionModule as OriginalCollision
from tools.test_tools.fragmentation_opt_3 import (
    FragmentationModule as OriginalFragmentation,
)


def assert_state_equal(first, second):
    for population in ("active", "derelict", "debris"):
        np.testing.assert_array_equal(
            getattr(first, population + "_counts"),
            getattr(second, population + "_counts"),
        )
        np.testing.assert_allclose(
            getattr(first, population + "_total_mass_kg"),
            getattr(second, population + "_total_mass_kg"),
            rtol=1e-12,
            atol=1e-9,
        )


def test_atmosphere_preserves_draws_and_mass_transfers():
    first = make_state()
    first.debris_counts[:] = 1000
    first.debris_total_mass_kg[:] = first.debris_counts * first.debris_mass_kg
    second = copy.deepcopy(first)
    a, b = OriginalAtmosphere(atmosphere_config), FastAtmosphere(atmosphere_config)
    for _ in range(20):
        a.step(first)
        b.step(second)
        assert_state_equal(first, second)
        assert a.removed_this_step == b.removed_this_step


def test_collision_draws_and_competing_inventories():
    first = make_state()
    first.dt = 1e9
    first.debris_counts[:] = 30
    second = copy.deepcopy(first)
    settings = SimpleNamespace(
        **{k: v for k, v in vars(collision_config_opt).items() if not k.startswith("_")}
    )
    settings.group_area_to_mass_bins = False
    a, b = OriginalCollision(settings), FastCollision(settings)
    for _ in range(20):
        a.step(first)
        b.step(second)
        assert first.collisions_this_step == second.collisions_this_step
        assert list(first.collisions_this_step) == list(second.collisions_this_step)
        reserved = {}
        for (left, right), n in second.collisions_this_step.items():
            for e in (left, right):
                reserved[e] = reserved.get(e, 0) + n
        for e, n in reserved.items():
            assert n <= second.get_entity_counts([e])[0]


def test_grouped_collision_channel_law_and_without_replacement():
    # One length class, two A/M bins with inventories 3 and 7.
    counts = np.array([[0, 0, 3, 7]], dtype=np.int64)
    coefficients = np.zeros((1, 3, 3))
    coefficients[0, 2, 2] = 1.0
    rng = np.random.default_rng(8)
    first = np.zeros(10, dtype=int)
    for _ in range(10000):
        tally, order, used = grouped_collisions(
            coefficients, counts, 2, 1e5, rng, np.ones((1, 4, 4), dtype=np.bool_)
        )
        first[order[0, 0]] += 1
        # Triangular channel indices: (2,2)=7, (2,3)=8, (3,3)=9.
        assert tally[0].sum() == 5
        assert 2 * tally[0, 7] + tally[0, 8] == 3
        assert 2 * tally[0, 9] + tally[0, 8] == 7
    expected = np.array([3, 21, 21]) / 45
    np.testing.assert_allclose(first[7:] / 10000, expected, atol=0.02)


def test_mass_correction_matches_reference_on_identical_clouds():
    state = make_state()
    original = OriginalFragmentation({})
    original.build_area_to_mass_table(state)
    order = np.column_stack(
        (original.heaviest_length_bin, original.heaviest_area_to_mass_bin)
    )
    for budget in (1e-8, 0.001, 0.1, 1000.0):
        clouds = np.random.default_rng(7).poisson(
            3, size=(100, *state.debris_mass_kg.shape)
        )
        expected = clouds.copy()
        tally = original.new_tally(state)
        original.conserve_mass(
            state, expected, budget, None, np.random.default_rng(123), tally
        )
        rng = np.random.default_rng(123)
        removed = added = 0
        for cloud in clouds:
            r, a = balance_cloud(
                cloud,
                state.debris_mass_kg,
                budget,
                order,
                original.area_to_mass_cumulative,
                len(state.length_edges_m) - 2,
                rng,
            )
            removed += r
            added += a
        np.testing.assert_array_equal(clouds, expected)
        assert removed == tally["fragments_removed_for_mass"]
        assert added == tally["large_fragments_added"]


class BookkeepingOracle(OriginalFragmentation):
    # Use the same exact-law sampler to isolate changes in population bookkeeping.
    sample_breakups = FastFragmentation.sample_breakups


@pytest.mark.parametrize("conserve", [True, False])
def test_fragmentation_bookkeeping_matches_reference(conserve):
    first = make_state(seed=51)
    first.debris_counts[:] = 10000
    first.debris_total_mass_kg[:] = first.debris_counts * first.debris_mass_kg
    # Deliberately interleave the compiled path with age-sampling fallbacks.
    entities = [
        ("debris", 1, 0, 1),
        ("derelict", 1, 0, 0),
        ("debris", 1, 3, 2),
        ("active", 1, 0, 0),
        ("debris", 1, 8, 3),
    ]
    for i in range(len(entities)):
        for j in range(i, len(entities)):
            first.collisions_this_step[tuple(sorted((entities[i], entities[j])))] = 2
    second = copy.deepcopy(first)
    settings = {"enforce_mass_conservation": conserve}
    a, b = BookkeepingOracle(settings), FastFragmentation(settings)
    a.step(first)
    b.step(second)
    assert_state_equal(first, second)
    for key in a.last_step:
        if key == "fragmentation_time_s":
            continue
        if key == "events_by_type":
            assert a.last_step[key] == b.last_step[key]
        else:
            np.testing.assert_allclose(
                a.last_step[key], b.last_step[key], rtol=1e-10, atol=1e-8, err_msg=key
            )


def test_breakup_distribution_matches_reference():
    state = make_state()
    original = OriginalFragmentation({})
    fast = FastFragmentation({})
    for model in (original, fast):
        model.build_area_to_mass_table(state)
    # Independent streams: compare moments of full mass-corrected clouds.
    means = []
    errors = []
    for model in (original, fast):
        rng = np.random.default_rng(832)
        samples = []
        for _ in range(1500):
            summary = model.new_tally(state)
            cloud = model.sample_breakups(state, 1.0, 1.0, 1, 1.0, 2.0, rng, summary)
            samples.append(
                [cloud.sum(), (cloud * state.debris_mass_kg).sum(), cloud[0].sum()]
            )
        samples = np.asarray(samples)
        means.append(samples.mean(axis=0))
        errors.append(samples.var(axis=0, ddof=1) / len(samples))
    assert np.all(np.abs(means[0] - means[1]) < 6 * np.sqrt(errors[0] + errors[1]))


def test_parallel_shells_are_reproducible_across_worker_counts():
    state = make_state(seed=8)
    state.debris_counts[:] = 10000
    state.debris_total_mass_kg[:] = state.debris_counts * state.debris_mass_kg
    for shell in range(3):
        state.collisions_this_step[
            (("debris", shell, 0, 1), ("debris", shell, 0, 1))
        ] = 1000
    first, second = copy.deepcopy(state), copy.deepcopy(state)
    a = FastFragmentation(SimpleNamespace(parallel_shells=1))
    b = FastFragmentation(SimpleNamespace(parallel_shells=4))
    a.step(first)
    b.step(second)
    assert_state_equal(first, second)
    for model in (a, b):
        model._executor.shutdown()


def test_surviving_targets_can_receive_repeated_noncatastrophic_hits():
    state = make_state(seed=3)
    state.active_counts[:] = 0
    state.derelict_counts[:] = 0
    state.derelict_counts[1, 0] = 1
    state.derelict_total_mass_kg[:] = state.derelict_counts * 500.0
    state.debris_counts[:] = 0
    state.debris_counts[1, 0, -1] = 10000
    state.debris_total_mass_kg[:] = state.debris_counts * state.debris_mass_kg
    state.fragmentationModule = FastFragmentation({})
    state.dt = 1e12
    config = SimpleNamespace(
        **{k: v for k, v in vars(collision_config_opt).items() if not k.startswith("_")}
    )
    config.reuse_surviving_targets = True
    config.debris_debris = False
    model = FastCollision(config)
    model.step(state)
    assert sum(state.collisions_this_step.values()) == 10000
    assert state.derelict_counts[1, 0] == 1
    assert state.debris_counts[1, 0, -1] == 10000


def test_monthly_recorder_keeps_event_totals_and_flushes(tmp_path):
    import csv

    from tools.acceleration.recorder import RecorderModule

    state = make_state()
    path = tmp_path / "snapshots.csv"
    recorder = RecorderModule(
        SimpleNamespace(output_path=path, record_interval_seconds=100.0)
    )
    for _ in range(7):
        state.dt = 30.0
        state.time += 30.0
        state.collisions_this_step = {(("active", 1, 0, 0), ("derelict", 1, 0, 0)): 3}
        recorder.step(state)
    recorder.finish(state)
    with path.open() as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 6
    assert sum(int(row["collision_events"]) for row in rows) == 21
    assert float(rows[-1]["time_s"]) == 210.0
