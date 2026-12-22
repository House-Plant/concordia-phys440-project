"""Regressions against the modules actually selected by today's default config."""

import copy
from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_acceleration import BookkeepingOracle, assert_state_equal
from tests.test_fragmentation import make_state
from tools.collision.full import CollisionModule as FastCollision
from tools.fragmentation.full import FragmentationModule as FastFragmentation
from tools.recorder.recorder import RecorderModule as FastRecorder
from tools.core.config import full_config as opt_config
from tools.reference.config import core_config as default_config
from tools.recorder.recorder import RecorderModule
from tools.reference.config import collision_config_opt, fragmentation_config_opt
from tools.reference.collision_opt_2 import CollisionModule as DefaultCollision


def public_settings(module):
    return {k: v for k, v in vars(module).items() if not k.startswith("_")}


def test_accelerated_configs_share_all_default_physical_inputs():
    from tools.reference.config import compiled_config as exact_config

    numerical = {"default_module_paths", "dt_max", "n", "collision_window_seconds"}
    for name, value in public_settings(default_config).items():
        if name not in numerical:
            for config in (opt_config, exact_config):
                if isinstance(value, np.ndarray):
                    np.testing.assert_array_equal(getattr(config, name), value)
                else:
                    assert getattr(config, name) == value, name
    for name in numerical - {"default_module_paths"}:
        assert getattr(exact_config, name) == getattr(default_config, name)
    for config in (opt_config, exact_config):
        assert config.default_module_paths is not default_config.default_module_paths
        assert (
            config.default_module_paths["scp"]
            == default_config.default_module_paths["scp"]
        )
    assert default_config.default_module_paths["ccp"].endswith(
        "collision_config_opt.py"
    )


def test_acceleration_initializes_the_same_esa_environment_and_source_model(
    monkeypatch,
):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from benchmark_simulation import build

    normal = build(42, "src/tools/reference/config/core_config.py")
    fast = build(42, "src/tools/core/config/full_config.py")
    assert_state_equal(normal.state, fast.state)
    assert fast.state.debris_counts[:, 0].sum() > 0  # ESA millimetre background
    assert type(fast.sourcesink) is type(normal.sourcesink)
    for name in ("operational_lifetime_years", "pmd_compliance_fraction"):
        assert getattr(fast.sourcesink, name) == getattr(normal.sourcesink, name)
    assert (
        fast.sourcesink.config.launch_scenario
        == normal.sourcesink.config.launch_scenario
    )
    # Same launch integration, age progression, mature-only retirement and mass
    # transfers under identical source RNG/dt, before any backend draw differences.
    for sim in (normal, fast):
        sim.state.dt = 0.25 * 31557600
        sim.sourcesink.step(sim.state)
    assert_state_equal(normal.state, fast.state)


@pytest.mark.parametrize("mode", ["ungrouped", "grouped", "hybrid"])
@pytest.mark.parametrize("avoidance", [False, True])
def test_accelerated_coefficients_match_default_grouped_avoidance(mode, avoidance):
    state = make_state()
    state.debris_counts[1] = np.random.default_rng(93).integers(
        1, 500, state.debris_counts[1].shape
    )
    state.dt = 1.0
    config = SimpleNamespace(**public_settings(collision_config_opt))
    if not avoidance:
        config.active_active_avoidance = config.active_inactive_avoidance = 0.0
    config.group_area_to_mass_bins = mode != "ungrouped"
    config.hybrid = config.reuse_surviving_targets = mode == "hybrid"
    state.fragmentationModule = FastFragmentation({})
    fast = FastCollision(config)
    fast.step(state)
    reference = DefaultCollision(config)
    entities, counts = reference.get_shell_entities(state, 1)
    channels, coefficients = reference.get_collision_channels(state, entities, 1)
    expected = {
        tuple(sorted((entities[i][:3], entities[j][:3]))): rate
        for (i, j), rate in zip(
            channels, reference.get_collision_rates(channels, coefficients, counts)
        )
    }
    full_counts = np.r_[
        state.active_counts[1].sum(),
        state.derelict_counts[1].sum(),
        state.debris_counts[1].ravel(),
    ]
    actual = {}
    for (i, j), coefficient in zip(fast._all_channels, fast._all_coefficients[1]):
        a, b = fast._entities[1][i], fast._entities[1][j]
        pairs = (
            full_counts[i] * (full_counts[i] - 1) / 2
            if i == j
            else full_counts[i] * full_counts[j]
        )
        key = tuple(sorted((a[:3], b[:3])))
        actual[key] = actual.get(key, 0) + pairs * coefficient
    assert actual == pytest.approx(expected, rel=1e-12, abs=1e-30)
    active_pair = (("active", 1, 0), ("active", 1, 0))
    assert (actual[active_pair] == 0) == avoidance


@pytest.mark.parametrize(
    "length,expected", [(0.001, 0.0001), (0.01, 0.1), (0.1, 1), (1.0, 1)]
)
def test_accelerated_default_disabling_retains_nasa_anchors(length, expected):
    state = make_state()
    state.length_edges_m = np.array([length / np.sqrt(2), length * np.sqrt(2)])
    model = FastFragmentation(fragmentation_config_opt)
    assert model.size_dependent_disabling
    assert model.disabling_probability(state, ("debris", 1, 0, 0)) == pytest.approx(
        expected
    )


def test_active_fallback_retains_disabling_age_and_mass_bookkeeping():
    first = make_state(seed=72)
    first.active_counts[1] = 5000
    first.active_total_mass_kg[:] = first.active_counts * 500.0
    first.debris_counts[1, 0, 4] = 10000
    first.debris_total_mass_kg[:] = first.debris_counts * first.debris_mass_kg
    first.collisions_this_step[(("active", 1, 0, 0), ("debris", 1, 0, 4))] = 2000
    second = copy.deepcopy(first)
    settings = SimpleNamespace(**public_settings(fragmentation_config_opt))
    settings.print_summary_at_exit = False
    normal, fast = BookkeepingOracle(settings), FastFragmentation(settings)
    before = sum(
        getattr(first, population + "_total_mass_kg").sum()
        for population in ("active", "derelict", "debris")
    )
    normal.step(first)
    fast.step(second)
    assert_state_equal(first, second)
    disabled = fast.last_step["disabled_satellites"]
    assert 0 < disabled < 2000
    assert disabled == normal.last_step["disabled_satellites"]
    after = sum(
        getattr(second, population + "_total_mass_kg").sum()
        for population in ("active", "derelict", "debris")
    )
    assert after == pytest.approx(before, rel=1e-13)


def test_shared_recorder_writes_identical_intervals_and_event_totals(tmp_path):
    state = make_state()
    normal_path, fast_path = tmp_path / "normal.csv", tmp_path / "fast.csv"
    recorders = [
        cls(SimpleNamespace(output_path=path, record_interval_seconds=100.0))
        for cls, path in ((RecorderModule, normal_path), (FastRecorder, fast_path))
    ]
    for _ in range(7):
        state.dt = 30.0
        state.time += state.dt
        state.collisions_this_step = {(("active", 1, 0, 0), ("derelict", 1, 0, 0)): 3}
        for recorder in recorders:
            recorder.step(state)
    for recorder in recorders:
        recorder.finish(state)
        recorder.finish(state)
    assert normal_path.read_bytes() == fast_path.read_bytes()
