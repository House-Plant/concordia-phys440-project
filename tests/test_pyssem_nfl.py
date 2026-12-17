"""Launch-cutoff references must share the saved stochastic starting inventory."""

import copy
import json

import numpy as np
import pandas as pd
import pytest

from tools.validation.pyssem import (
    YEAR,
    current_metadata,
    run_reference,
    species_inputs,
)
from tools.validation.pyssem_nfl import prepare_cutoff, verify_cutoff


def small_inputs():
    metadata = current_metadata("linear", 30, 2, 0.9)
    metadata["core_config"].update(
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
    initial = dict(
        active_counts=np.array([[100], [20]]),
        derelict_counts=np.array([[3], [5]]),
        debris_counts=np.array([[[10]], [[20]]]),
    )
    for population in ("active", "derelict", "debris"):
        initial[f"{population}_total_mass_kg"] = initial[f"{population}_counts"] * (
            0.1 if population == "debris" else 500
        )
    return metadata, initial


def test_cutoff_mean_and_pooled_mass_preserve_native_initial_inventory(
    tmp_path, monkeypatch
):
    metadata, first = small_inputs()
    first["debris_total_mass_kg"] = np.array([[[10.0]], [[80.0]]])
    second = copy.deepcopy(first)
    second["active_counts"] *= 2
    second["active_total_mass_kg"] *= 2
    second["debris_counts"] = np.array([[[30]], [[40]]])
    second["debris_total_mass_kg"] = np.array([[[60.0]], [[40.0]]])
    cases = [
        dict(path=str(tmp_path / f"seed{seed}"), metadata=dict(metadata, seed=seed))
        for seed in (42, 43)
    ]

    def recover(case, cache):
        return copy.deepcopy(first if case["metadata"]["seed"] == 42 else second), dict(
            seed=case["metadata"]["seed"],
            counts_and_ages_exact=True,
            shell_masses_match=True,
        )

    monkeypatch.setattr("tools.validation.pyssem_nfl.recover_cutoff", recover)
    initial, report = prepare_cutoff(dict(metadata=metadata, cases=cases), tmp_path)
    np.testing.assert_array_equal(initial["active_counts"], [[150], [30]])
    np.testing.assert_array_equal(initial["debris_counts"], [[[20]], [[30]]])
    np.testing.assert_allclose(initial["debris_species_mass_kg"], [[1.9]])
    specs, populations, receiver = species_inputs(metadata, initial, 0.1)
    np.testing.assert_allclose(
        sum(populations.values()),
        initial["active_counts"].sum(1)
        + initial["derelict_counts"].sum(1)
        + initial["debris_counts"].sum((1, 2)),
    )
    debris_mass = sum(
        populations[s["sym_name"]].sum() * s["mass"]
        for s in specs
        if s["sym_name"] not in ("S", receiver)
    )
    assert debris_mass == pytest.approx(95.0)
    assert report["realizations"] == 2
    assert report["start_year"] == 30


def test_native_nfl_reference_starts_at_supplied_state_with_no_launches(
    tmp_path, monkeypatch
):
    metadata, initial = small_inputs()

    def wrong_initial(*args):
        pytest.fail(
            "A cutoff reference must not reload the original initial environment"
        )

    monkeypatch.setattr("tools.validation.pyssem.load_initial", wrong_initial)
    directory = tmp_path / "reference"
    environment = run_reference(
        dict(metadata=metadata, cases=[]),
        directory,
        tmp_path / "calibration",
        minimum_length=0.1,
        interval=0.2,
        rtol=1e-9,
        atol=1e-9,
        initial=initial,
        start_year=30,
        initialization=dict(protocol="launch_cutoff_ensemble_mean"),
    )
    np.testing.assert_array_equal(environment.year.iloc[[0, -1]], [30, 32])
    assert environment.active_count.iloc[0] == 120
    expected = 120 * np.exp(-2 / 15)
    assert environment.active_count.iloc[-1] == pytest.approx(expected, rel=1e-7)
    assert environment.inactive_count.iloc[0] == 38
    assert environment.inactive_count.iloc[-1] == pytest.approx(
        38 + 0.1 * (120 - expected), rel=1e-7
    )
    launch = json.loads((directory / "launch_inputs.json").read_text())
    assert launch["launches_enabled"] is False
    assert launch["scenario"] == "none"
    assert launch["relative_cutoff_year"] == 0
    assert not any(launch["annual_shell_rates"])
    saved = json.loads((directory / "metadata.json").read_text())
    assert saved["status"] == "complete"
    assert saved["comparison_start_year"] == 30


def test_cutoff_verification_checks_ages_and_joint_length_marginals(monkeypatch):
    metadata, initial = small_inputs()
    data = pd.DataFrame(
        dict(
            time_s=[30 * YEAR] * 2,
            shell_index=[0, 1],
            active_count=[100, 20],
            derelict_count=[3, 5],
            debris_count=[10, 20],
            active_age_bin=[100, 20],
            derelict_age_bin=[3, 5],
            debris_under_1_m=[10, 20],
            active_total_mass_kg=[50000, 10000],
            derelict_total_mass_kg=[1500, 2500],
            debris_total_mass_kg=[1, 2],
        )
    )
    monkeypatch.setattr("tools.validation.pyssem_nfl.cutoff_rows", lambda case: data)
    case = dict(path="saved", metadata=dict(metadata, seed=42))
    assert verify_cutoff(initial, case)["counts_and_ages_exact"]
    data.loc[0, "active_age_bin"] -= 1
    with pytest.raises(AssertionError):
        verify_cutoff(initial, case)
