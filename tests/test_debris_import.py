import numpy as np
import pandas as pd
import pytest

from tools.core.config import default_config as grid
from tools.data_import import esa_interpreter, satcat_interpreter
from tools.data_import.population_interpreter import integer_counts, read_debris


def test_density_conversion_uses_overlap_volume_and_differential_population(tmp_path):
    path = tmp_path / "density.csv"
    pd.DataFrame(
        {
            "altitude_lower_km": [200, 250],
            "altitude_upper_km": [250, 300],
            "above_1cm_km3": [3e-7, 9e-7],
            "above_10cm_km3": [1e-7, 4e-7],
        }
    ).to_csv(path, index=False)
    counts = esa_interpreter.read_debris_background(
        path,
        np.array([225e3, 275e3]),
        np.array([0.001, 0.01, 0.1, 1]),
        np.array([0.001, 0.01, 0.1, 1, 10]),
    )
    volume = 4 * np.pi / 3 * np.diff((6371 + np.array([225, 250, 275])) ** 3)
    expected = volume @ np.array([2e-7, 5e-7])
    assert counts[:, 1].sum() == round(expected)
    assert counts[:, 0].sum() == round(expected * (230e6 / 1.5e6))
    assert counts[:, 2].sum() == 0
    assert np.count_nonzero(counts[:, 1]) > 1


def test_esa_background_is_conserved_when_shells_are_merged():
    args = (grid.length_edges_m, grid.area_to_mass_edges_m2_per_kg)
    fine = esa_interpreter.read_debris_background(
        esa_interpreter.PROFILE_PATH, grid.shell_edges_m, *args
    )
    coarse = esa_interpreter.read_debris_background(
        esa_interpreter.PROFILE_PATH, np.array([200e3, 2000e3]), *args
    )
    assert fine.sum() == coarse.sum() == 52004851
    assert fine[:, 0].sum() == 51667887
    assert fine[:, 1].sum() == 336964
    assert fine[:, 2:].sum() == 0


def test_combined_interpreter_preserves_catalogue_and_adds_only_supported_sizes():
    args = dict(
        shell_edges_m=grid.shell_edges_m,
        age_edges=grid.age_edges,
        length_edges_m=grid.length_edges_m,
        area_to_mass_edges_m2_per_kg=grid.area_to_mass_edges_m2_per_kg,
        reference_date=grid.reference_date,
    )
    path = esa_interpreter.PROFILE_PATH.parents[1] / "satcat.csv"
    catalogue = satcat_interpreter.read_satcat(path, **args)
    combined = esa_interpreter.read_satcat(path, **args)
    for name in ("active_counts", "derelict_counts"):
        np.testing.assert_array_equal(combined[name], catalogue[name])
    np.testing.assert_array_equal(
        combined["debris_counts"][:, 2:], catalogue["debris_counts"][:, 2:]
    )
    assert (
        combined["debris_counts"].sum() - catalogue["debris_counts"].sum() == 52004851
    )


def test_millimetre_approximation_can_be_disabled_without_changing_centimetres():
    args = (
        esa_interpreter.PROFILE_PATH,
        grid.shell_edges_m,
        grid.length_edges_m,
        grid.area_to_mass_edges_m2_per_kg,
    )
    combined = esa_interpreter.read_debris_background(*args)
    observed = esa_interpreter.read_debris_background(
        *args, millimetre_to_centimetre_ratio=0
    )
    assert observed[:, 0].sum() == 0
    np.testing.assert_array_equal(combined[:, 1:], observed[:, 1:])


def test_weighted_population_import_preserves_mean_mass_and_filters_grid(tmp_path):
    path = tmp_path / "population.csv"
    pd.DataFrame(
        {
            "altitude_m": [225e3, 225e3, 275e3, 500e3],
            "length_m": [0.02, 0.03, 0.2, 0.02],
            "area_to_mass_m2_per_kg": [0.1, 0.1, 0.01, 0.1],
            "count": [1.4, 2.4, 2.2, 100],
            "mass_kg": [0.2, 0.4, 4.0, 1.0],
        }
    ).to_csv(path, index=False)
    counts, masses = read_debris(
        path,
        np.array([200e3, 250e3, 300e3]),
        np.array([0.01, 0.1, 1]),
        np.array([0.001, 0.05, 1]),
    )
    assert counts.sum() == 6
    assert counts[0, 0, 1] == 4
    assert masses[0, 0, 1] / 4 == pytest.approx((1.4 * 0.2 + 2.4 * 0.4) / 3.8)
    assert masses[1, 1, 0] == 8
    assert np.all(masses[counts == 0] == 0)


def test_integer_allocation_does_not_erase_small_cells_or_inflate_total():
    expected = np.full((36, 4), 0.4)
    counts = integer_counts(expected)
    assert counts.sum() == round(expected.sum())
    assert counts.dtype == np.int64
