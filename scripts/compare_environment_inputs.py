"""Compare launch driving forces and initial debris, without collision evolution.

Run with the repository Python. Outputs go to results/environment_inputs/.
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from tools.core.config import default_config as grid
from tools.core.controller import PROJECT_ROOT
from tools.data_import import esa_interpreter, satcat_interpreter
from tools.sourcesink.projections import LaunchProjection

output = PROJECT_ROOT / "results/environment_inputs"
output.mkdir(parents=True, exist_ok=True)
path = PROJECT_ROOT / grid.initial_state_path
years = (2023, 2024, 2025)
scenarios = ("none", "constant", "linear", "moderate", "high")
times = np.arange(51)
rows = []
fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), layout="constrained")
for scenario in scenarios:
    projection = LaunchProjection.from_satcat(path, grid.shell_edges_m, years, scenario)
    annual = [projection.expected_launches(t, 1).sum() for t in times]
    axes[0].plot(times + 2026, annual, label=scenario)
    for horizon in (20, 50):
        expected = projection.expected_launches(0, horizon).sum()
        sampled = np.random.default_rng(440).poisson(expected, size=2000)
        rows.append(
            dict(
                scenario=scenario,
                years=horizon,
                expected_launches=expected,
                ensemble_mean=sampled.mean(),
                ensemble_std=sampled.std(ddof=1),
            )
        )
summary = pd.DataFrame(rows)
summary.to_csv(output / "launch_comparison.csv", index=False)
print(summary.round(1).to_string(index=False))
axes[0].set(
    xlabel="Scenario year (t=0 labelled 2026)",
    ylabel="Payloads per year",
    title="Launch sensitivities, not forecasts",
)
axes[0].legend()

args = dict(
    shell_edges_m=grid.shell_edges_m,
    age_edges=grid.age_edges,
    length_edges_m=grid.length_edges_m,
    area_to_mass_edges_m2_per_kg=grid.area_to_mass_edges_m2_per_kg,
    reference_date=grid.reference_date,
)
catalogue = satcat_interpreter.read_satcat(path, **args)
combined = esa_interpreter.read_satcat(path, **args)
altitude = grid.shell_midpoints_m / 1000
background_by_length = (combined["debris_counts"] - catalogue["debris_counts"]).sum(
    axis=2
)
millimetres = background_by_length[:, 0]
background = background_by_length[:, 1]
large = catalogue["debris_counts"].sum(axis=(1, 2))
axes[1].plot(altitude, background, label="ESA 1-10 cm background")
axes[1].plot(altitude, millimetres, label="Scaled 1-10 mm approximation")
axes[1].plot(altitude, large, label="Catalogue large objects (legacy sizes)")
axes[1].set(
    xlabel="Altitude (km)",
    ylabel="Objects per 50 km shell",
    title="Initial population: approximate millimetre profile",
)
axes[1].legend()
pd.DataFrame(
    dict(
        altitude_km=altitude,
        background_1_to_10mm=millimetres,
        background_1_to_10cm=background,
        catalogue_large=large,
    )
).to_csv(output / "initial_debris.csv", index=False)
fig.savefig(output / "environment_inputs.png", dpi=180)
print(f"Initial 1-10 cm background: {background.sum():,}")
print(f"Estimated 1-10 mm background: {millimetres.sum():,}")
print(f"Catalogue large-object approximation: {large.sum():,}")
print(f"Output: {output}")
