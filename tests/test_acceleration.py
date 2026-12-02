"""Differential checks against the retained numerical and bookkeeping rules."""

import copy
import pickle
from pathlib import Path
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


@pytest.mark.parametrize("speed", [1000.0, 10000.0])
def test_derelict_projectile_is_removed_by_heavier_debris(speed):
    first = make_state(seed=9)
    first.active_counts[:] = first.active_total_mass_kg[:] = 0
    first.debris_counts[:] = first.debris_total_mass_kg[:] = 0
    first.debris_counts[1, -1, 0] = 10
    first.debris_total_mass_kg[1, -1, 0] = 10 * first.debris_mass_kg[-1, 0]
    first.relative_speed_m_s[:] = speed
    assert first.debris_mass_kg[-1, 0] > 500
    first.collisions_this_step[
        tuple(sorted((("derelict", 1, 0, 0), ("debris", 1, 11, 0))))
    ] = 2
    second = copy.deepcopy(first)
    normal, fast = BookkeepingOracle({}), FastFragmentation({})
    normal.step(first)
    fast.step(second)
    assert_state_equal(first, second)
    assert second.derelict_counts.sum() == 18
    assert fast.last_step["destroyed_derelict"] == 2
    assert fast.last_step["catastrophic_events"] == (2 if speed == 10000 else 0)
    assert fast.last_step["skipped_events"] == 0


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
        state.collisions_this_step[
            (("active", shell, 0, 0), ("debris", shell, 0, 1))
        ] = 3
    first, second = copy.deepcopy(state), copy.deepcopy(state)
    a = FastFragmentation(SimpleNamespace(parallel_shells=1, batch_shells=False))
    b = FastFragmentation(SimpleNamespace(parallel_shells=4, batch_shells=True))
    a.step(first)
    b.step(second)
    assert_state_equal(first, second)
    for model in (a, b):
        if hasattr(model, "_executor"):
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
    state.dt = 1e20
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


def test_validation_of_recorded_checkpoint_preserves_source_csv(tmp_path, monkeypatch):
    from tools.acceleration.recorder import RecorderModule

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from validate_acceleration import load_trial

    state = make_state()
    path = tmp_path / "research_output.csv"
    recorder = RecorderModule(SimpleNamespace(output_path=path))
    state.recorderModule = recorder
    saved = pickle.dumps(SimpleNamespace(state=state, recorder=recorder))
    path.write_text("existing simulation output\n")
    trial = load_trial(saved)
    trial.recorder.step(trial.state)
    assert path.read_text() == "existing simulation output\n"
    assert trial.recorder is trial.state.recorderModule


def test_bulk_response_preserves_large_sample_moments():
    from tools.acceleration.kernels import aggregate_response

    means = np.array([[[2.0, 3.0, 0.0, 0.0], [2.0, 3.0, 0.0, 0.0]]])
    factors = np.zeros((1, 2, 4, 4))
    factors[0, :, 0, 0] = 0.5
    factors[0, :, 1, 1] = 0.75
    # Equivalent endpoint covariances with opposite eigenvector signs must not
    # cancel when interpolating at a mass between the endpoints.
    factors[0, 1] *= -1
    rng = np.random.default_rng(103)
    draws = np.array(
        [
            aggregate_response(10000, 1.5, 0, means, factors, np.array([0]), 0, 1, rng)
            for _ in range(5000)
        ]
    )
    np.testing.assert_allclose(draws[:, :2].mean(0), [20000.0, 30000.0], atol=4.0)
    np.testing.assert_allclose(draws[:, :2].var(0), [2500.0, 5625.0], rtol=0.08)
    assert np.all(draws >= 0)


@pytest.mark.parametrize(
    "mean,variance",
    [(1280.0, 1267200.0), (7.68, 1536.0), (12.8, 11.52), (2.2, 0.18)],
)
def test_rare_count_sampler_preserves_burst_mean_and_variance(mean, variance):
    from tools.acceleration.kernels import nonnegative_count

    rng = np.random.default_rng(83)
    draws = np.array([nonnegative_count(rng, mean, variance) for _ in range(100000)])
    assert np.all(draws >= 0)
    assert abs(draws.mean() - mean) < 6 * np.sqrt(variance / len(draws))
    np.testing.assert_allclose(draws.var(), variance, rtol=0.08)


def test_bulk_interpolation_preserves_expected_mass_between_grid_nodes():
    from tools.acceleration.kernels import aggregate_response

    means = np.array([[[1.0, 0.0, 0.0], [2.0, 0.0, 0.0]]])
    factors = np.zeros((1, 2, 3, 3))
    result = aggregate_response(
        10000, 1.5, 0, means, factors, np.array([0]), 0, 1, np.random.default_rng(4)
    )
    assert result[0] == 15000


def test_residual_integration_retains_rare_fragment_probability():
    from tools.acceleration.kernels import residual_moments

    masses = np.array([[0.1, 0.02, 0.005], [1.0, 0.2, 0.05]])
    probabilities = np.array([[0.1, 0.6, 0.3], [0.6, 0.399, 0.001]])
    mean = np.zeros(8)
    second = np.zeros(6)
    residual_moments(0.21, masses, probabilities, 1, mean, second)
    np.testing.assert_allclose(mean[:6] @ masses.ravel(), 0.21, rtol=1e-14)
    np.testing.assert_allclose(mean[5], 0.001 * 0.21 / 0.05)
    np.testing.assert_allclose(second[5], 0.001 * (16 + 9 * 0.2))


def test_importance_response_moments_match_original_sampler():
    from tools.acceleration.binomial_tables import prepare
    from tools.acceleration.kernels import response_moments, response_samples

    masses = np.array([[0.1, 0.02, 0.005], [1.0, 0.2, 0.05]])
    probabilities = np.array([[0.1, 0.6, 0.3], [0.6, 0.399, 0.001]])
    expected = np.array([5.0, 0.5])
    cumulative = probabilities.cumsum(1)
    proposal = probabilities[None].copy()
    proposal[0, 1] *= 0.5 / 0.999
    proposal[0, 1, -1] = 0.5
    order = np.column_stack(
        np.unravel_index(np.argsort(masses, axis=None)[::-1], masses.shape)
    )
    cdf, li, ai = prepare(expected[None], probabilities)
    mean, covariance, sem = response_moments(
        expected,
        probabilities,
        proposal,
        cumulative,
        masses,
        order,
        1,
        True,
        np.random.default_rng(40),
        cdf,
        li[0],
        ai,
        16384,
        0.21,
        np.array([[1, 2]]),
    )
    draws = response_samples(
        expected,
        probabilities,
        cumulative,
        masses,
        order,
        1,
        True,
        np.random.default_rng(41),
        cdf,
        li[0],
        ai,
        100000,
        0.21,
    )
    error = np.sqrt(draws.var(0) / len(draws) + sem**2)
    assert np.all(np.abs(mean - draws.mean(0)) < 6 * error + 1e-5)
    np.testing.assert_allclose(mean[:6] @ masses.ravel(), 0.21, rtol=1e-12)
    assert np.linalg.eigvalsh(covariance).min() > -1e-8


def test_tau_leap_keeps_critical_inventory_exact():
    from tools.acceleration.kernels import leaped_collisions

    channels = np.array([[2, 2]], dtype=np.int64)
    consumed = np.ones((1, 3, 3), dtype=np.bool_)
    exposure = consumed.astype(float)
    rng = np.random.default_rng(12)
    values = []
    for _ in range(2000):
        counts = np.array([[0, 0, 100000]], dtype=np.int64)
        coefficients = np.array([[100 / (100000.0 * 99999 / 2)]])
        tally, order, used, bulk = leaped_collisions(
            channels, coefficients, counts, 1.0, rng, consumed, exposure, 0.005, 32
        )
        values.append(tally.sum())
        assert bulk == tally.sum()
    assert abs(np.mean(values) - 100) < 1.0
    assert abs(np.var(values) - 100) < 10.0
    tally, order, used, bulk = leaped_collisions(
        channels,
        np.array([[1.0]]),
        np.array([[0, 0, 4]]),
        100.0,
        rng,
        consumed,
        exposure,
        0.005,
        32,
    )
    assert tally.sum() == 2 and bulk == 0


def test_hybrid_preserves_exact_channel_first_arrival_order():
    from tools.acceleration.kernels import collision_events, leaped_collisions

    counts = np.array([[10, 15, 800, 900]])
    channels = np.array([(i, j) for i in range(4) for j in range(i, 4)])
    coefficients = np.full((1, len(channels)), 1e-5)
    consumed = np.ones((1, 4, 4), dtype=np.bool_)
    expected, sequence = collision_events(
        channels, coefficients[0], counts[0], 1.0, np.random.default_rng(61)
    )
    tally, order, used, bulk = leaped_collisions(
        channels,
        coefficients,
        counts,
        1.0,
        np.random.default_rng(61),
        consumed,
        consumed.astype(float),
        0.005,
        10**15,
    )
    np.testing.assert_array_equal(tally[0], expected)
    np.testing.assert_array_equal(order[0, : used[0]], sequence)
    assert bulk == 0
