from types import SimpleNamespace

import numpy as np
import pytest
from scipy.integrate import quad

from tools.core.config import default_config as grid
from tools.core.controller import PROJECT_ROOT
from tools.sourcesink.projections import LaunchProjection, historical_launch_rates
from tools.sourcesink.sourcesink import SourceSinkModule

SCENARIOS = ("none", "constant", "linear", "moderate", "high")


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_integrated_launches_match_independent_quadrature(scenario):
    projection = LaunchProjection(np.array([30.0, 70.0]), 0.12, scenario)

    def rate(t):
        if scenario == "none":
            return 0.0
        if scenario == "constant":
            return 100.0
        if scenario == "linear":
            return 100 * (1 + 0.12 * t)
        cap = {"moderate": 2, "high": 4}[scenario]
        return 100 * cap / (1 + (cap - 1) * np.exp(-0.12 / (1 - 1 / cap) * t))

    expected = quad(rate, 3.7, 29.2)[0]
    assert projection.expected_launches(3.7, 25.5).sum() == pytest.approx(expected)
    pieces = sum(
        projection.expected_launches(t, 0.1) for t in np.arange(3.7, 29.2, 0.1)
    )
    np.testing.assert_allclose(pieces, projection.expected_launches(3.7, 25.5))


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_poisson_launch_ensemble_agrees_with_integrated_budget(scenario):
    projection = LaunchProjection(np.array([1000.0, 3000.0]), 0.1, scenario)
    expected = projection.expected_launches(0, 20)
    samples = np.random.default_rng(71).poisson(expected, size=(2000, 2))
    np.testing.assert_array_less(
        np.abs(samples.mean(axis=0) - expected), 6 * np.sqrt(expected / 2000) + 1e-8
    )


def test_history_counts_decayed_payloads_and_does_not_multiply_by_shell_count(tmp_path):
    path = tmp_path / "history.csv"
    path.write_text(
        "OBJECT_TYPE,ORBIT_CENTER,LAUNCH_DATE,APOGEE,PERIGEE,DECAY_DATE\n"
        "PAY,EA,2023-01-01,550,550,2024-01-01\n"
        "PAY,EA,2024-01-01,800,800,\n"
        "PAY,EA,2025-01-01,550,550,\n"
        "PAY,EA,2025-01-01,800,800,\n"
        "R/B,EA,2025-01-01,800,800,\n"
        "PAY,MA,2025-01-01,550,550,\n"
    )
    years = (2023, 2024, 2025)
    coarse = historical_launch_rates(path, np.array([200e3, 2000e3]), years)
    fine = historical_launch_rates(path, grid.shell_edges_m, years)
    np.testing.assert_array_equal(coarse[:, 0], [1, 1, 2])
    np.testing.assert_array_equal(fine.sum(axis=1), coarse[:, 0])


def test_source_sink_uses_simulation_time_and_configured_projection():
    module = SourceSinkModule(SimpleNamespace(launch_rates_per_year=999999))
    module.config.launch_scenario = "linear"
    module.launch_projection = LaunchProjection(np.array([10.0, 20.0]), 0.1, "linear")
    observed_means = []
    rng = SimpleNamespace(poisson=lambda mean: observed_means.append(mean) or 0)
    state = SimpleNamespace(
        dt=365.25 * 86400 * 0.25,
        time=365.25 * 86400 * 20,
        active_counts=np.zeros((2, 1), dtype=int),
        rng=lambda name: rng,
        advance_ages_satelites=lambda: None,
    )
    module.step(state)
    np.testing.assert_allclose(observed_means, [7.53125, 15.0625])


def test_real_history_calibration():
    projection = LaunchProjection.from_satcat(
        PROJECT_ROOT / "data/raw/satcat.csv",
        grid.shell_edges_m,
        (2023, 2024, 2025),
        "constant",
    )
    assert projection.expected_launches(0, 1).sum() == 4400
    # Empirical traffic should not inject the old uniform rate at high altitude.
    assert projection.annual_shell_rates[grid.shell_midpoints_m > 1500e3].sum() < 20
