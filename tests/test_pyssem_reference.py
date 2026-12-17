"""Check reference input mapping, native calibration, and launch integration."""

import copy
import json
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy.integrate import quad

from tools.sourcesink.projections import LaunchProjection
from tools.validation.pyssem import (
    ROOT,
    annual_launch_rate,
    calibration_cache,
    chunked_area_to_mass,
    current_metadata,
    integrate_model,
    integration_grid,
    load_initial,
    make_model,
    matrix_scenarios,
    physical_key,
    species_inputs,
    validate_inputs,
)
from tools.validation.pyssem_comparison import ensemble_comparison


@pytest.mark.parametrize("kind", [0, 5])
def test_chunked_native_am_matches_upstream_with_same_draws(kind):
    from pyssem.utils.collisions.NASA_SBM_Evolve import func_Am

    diameters = np.geomspace(0.001, 2, 1000)
    state = np.random.get_state()
    try:
        np.random.seed(127)
        expected = func_Am(diameters, kind)
        np.random.seed(127)
        actual = chunked_area_to_mass(diameters, kind)
        np.testing.assert_allclose(actual, expected, rtol=1e-14)
    finally:
        np.random.set_state(state)


@pytest.mark.parametrize("argument_order", ["signature", "caller"])
def test_cached_native_breakup_restores_rng_and_functions(tmp_path, argument_order):
    from pyssem.utils.collisions import NASA_SBM_Evolve as sbm
    from pyssem.utils.collisions import collisions

    original_am = sbm.func_Am
    original_evolve = collisions.evolve_bins_circular
    state = np.random.get_state()
    args = (
        0.01,
        0.001,
        0.05,
        0.02,
        10,
        10,
        [],
        np.array([0, 0.001, 1e5]),
        [],
        0.01,
    )
    args += ([], 0) if argument_order == "signature" else (0, [])
    with calibration_cache(tmp_path, 731):
        first = collisions.evolve_bins_circular(*args)
        second = collisions.evolve_bins_circular(*args)
        np.testing.assert_array_equal(first[0], second[0])
        assert first[0].sum() > 0
        # A single table serves equivalent shells and does not alter caller RNG.
        assert len(list(tmp_path.glob("*.npz"))) == 1
        after = np.random.get_state()
        np.testing.assert_array_equal(after[1], state[1])
        assert after[2:] == state[2:]
    assert sbm.func_Am is original_am
    assert collisions.evolve_bins_circular is original_evolve
    key = next(tmp_path.glob("*.npz")).stem
    try:
        np.random.seed(int(key[:8], 16))
        expected = original_evolve(*args)
        np.testing.assert_array_equal(first[0], expected[0])
    finally:
        np.random.set_state(state)
    with calibration_cache(tmp_path, 731):
        np.testing.assert_array_equal(
            collisions.evolve_bins_circular(*args)[0], first[0]
        )


@pytest.mark.parametrize("scenario", ["none", "constant", "linear", "moderate", "high"])
def test_reference_launch_rates_integrate_to_project_poisson_means(scenario):
    projection = LaunchProjection(np.array([20, 10]), 0.12, scenario)
    actual = np.array(
        [
            quad(lambda t: annual_launch_rate(projection, t)[i], 7, 31)[0]
            for i in range(2)
        ]
    )
    np.testing.assert_allclose(actual, projection.expected_launches(7, 24), rtol=1e-10)


def test_scenario_matrix_deduplicates_seeds_and_numerical_settings():
    assert len(matrix_scenarios(["growth"])) == 6
    assert len(matrix_scenarios(["no_launch"])) == 3
    assert len(matrix_scenarios(["launch_models"])) == 18
    assert len(matrix_scenarios(["growth", "no_launch", "launch_models"])) == 27
    metadata = current_metadata("linear", 50, 100, 0.9)
    changed = copy.deepcopy(metadata)
    changed.update(seed=123, variant="half_timestep")
    changed["core_config"]["dt_max"] /= 2
    changed["fragmentation_config"]["response_seed"] += 1
    assert physical_key(changed) == physical_key(metadata)
    changed["pmd"] = 0.99
    assert physical_key(changed) != physical_key(metadata)


def test_initial_mapping_preserves_counts_and_mass():
    metadata = current_metadata("linear", 50, 100, 0.9)
    initial = load_initial(metadata)
    before = initial["debris_counts"].copy()
    specifications, populations, receiver = species_inputs(metadata, initial, 0.001)
    np.testing.assert_array_equal(initial["debris_counts"], before)
    np.testing.assert_array_equal(
        sum(populations.values()),
        initial["active_counts"].sum(axis=1)
        + initial["derelict_counts"].sum(axis=1)
        + before.sum(axis=(1, 2)),
    )
    mapped_mass = sum(
        populations[s["sym_name"]].sum() * s["mass"]
        for s in specifications
        if s["sym_name"] not in ("S", receiver)
    )
    expected_mass = (
        before * np.asarray(metadata["core_config"]["debris_mass_kg"])
    ).sum()
    np.testing.assert_allclose(mapped_mass, expected_mass, rtol=1e-12)


def test_changed_saved_initialization_inputs_are_rejected():
    metadata = current_metadata("linear", 50, 100, 0.9)
    metadata["sha256"] = {"data/raw/satcat.csv": "outdated"}
    with pytest.raises(ValueError, match="Saved initialization input changed"):
        validate_inputs(metadata)


def test_launch_cutoff_is_an_exact_integration_boundary():
    props = SimpleNamespace(
        n_shells=2,
        species_length=1,
        species_names=["S"],
        x0=pd.DataFrame({"S": [10, 20]}),
        equations=[lambda *n: 0, lambda *n: 0],
    )
    model = SimpleNamespace(scenario_properties=props)
    projection = LaunchProjection(np.array([2, 4]), 0, "constant")
    times = integration_grid(3, 0.3, 0.2)
    actual = integrate_model(model, projection, times, 0.3)
    expected = np.array([10, 20])[None, :] + np.minimum(times, 0.3)[:, None] * [2, 4]
    np.testing.assert_allclose(actual[:, 0], expected, rtol=1e-10)


@pytest.mark.parametrize("lifetime", [15, None])
def test_native_pmd_only_matches_exponential_solution(tmp_path, lifetime):
    # A small two-shell native model verifies symbolic construction, population
    # ordering, PMD linking and propagation independently of collision outcomes.
    metadata = current_metadata("none", 0, 2, 0.9)
    metadata["growth_config"]["operational_lifetime_years"] = lifetime
    core = metadata["core_config"]
    core.update(
        shell_edges_m=[500000, 550000, 600000],
        shell_volumes_m3=[1e20, 1e20],
        relative_speed_m_s=[10000, 10000],
        atmospheric_density_kg_m3=[0, 0],
        age_edges=[0, 1e12],
        length_edges_m=[0.1, 1],
        area_to_mass_edges_m2_per_kg=[0.01, 0.1],
        debris_area_m2=[0.01],
        debris_mass_kg=[[0.1]],
    )
    metadata["collision_config"].update(
        {
            name: False
            for name in (
                "active_active",
                "active_derelict",
                "active_debris",
                "derelict_derelict",
                "derelict_debris",
                "debris_debris",
            )
        }
    )
    model, projection, receiver, _ = make_model(metadata, 0.1, tmp_path, 731)
    props = model.scenario_properties
    active = props.species_names.index("S")
    inactive = props.species_names.index(receiver)
    start = props.x0.to_numpy()
    times = integration_grid(2, 0, 0.2)
    values = integrate_model(model, projection, times, 0, rtol=1e-9, atol=1e-9)
    expected_active = start[:, active][None, :] * np.exp(
        -times[:, None] / lifetime if lifetime else np.zeros((len(times), 1))
    )
    np.testing.assert_allclose(values[:, active], expected_active, rtol=1e-7)
    expected_inactive = start[:, inactive] + 0.1 * (start[:, active] - expected_active)
    np.testing.assert_allclose(values[:, inactive], expected_inactive, rtol=1e-7)


def test_comparison_uses_ensemble_mean_and_rejects_short_histories():
    reference = pd.DataFrame(
        dict(year=[0, 1, 2], active_count=[10, 20, 30], inactive_count=[2, 4, 6])
    )
    one = reference.copy()
    two = reference.copy()
    two["active_count"] += 2
    result = ensemble_comparison(reference, [one, two])
    np.testing.assert_allclose(result.active_count_mean, [11, 21, 31])
    np.testing.assert_allclose(result.active_count_std, np.sqrt(2))
    with pytest.raises(ValueError, match="does not cover"):
        ensemble_comparison(reference, [one.iloc[:2]])


def test_dry_run_creates_no_output(tmp_path):
    output = tmp_path / "not-created"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/experiments/run_pyssem.py"),
            "--matrix",
            "all",
            "--dry-run",
            "--output",
            str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert json.loads(result.stdout)["reference_count"] == 27
    assert not output.exists()
