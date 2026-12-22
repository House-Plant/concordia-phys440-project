"""Compare the configured density with quiet NRLMSISE-00 solar sensitivities.

uv run --no-project --with nrlmsise00==0.1.2 python scripts/compare_density_reference.py
This comparison does not modify the simulation or install a project dependency.
"""

import csv
import math
from datetime import datetime
from pathlib import Path
from runpy import run_path

from nrlmsise00 import msise_model

root = Path(__file__).resolve().parents[1]
config = run_path(str(root / "src/tools/reference/config/core_config.py"))
rows = []
for altitude in (225, 425, 525, 825, 1125, 1525):
    row = dict(
        altitude_km=altitude,
        within_ccmc_documented_1000km_domain=altitude <= 1000,
        configured_kg_m3=config["atmospheric_reference_density_kg_m3"]
        * (config["atmospheric_reference_altitude_m"] / (altitude * 1000))
        ** config["atmospheric_density_power"],
    )
    for flux in (70, 150, 250):
        densities = []
        for month, day in ((3, 20), (6, 21), (9, 22), (12, 21)):
            for index in range(9):
                latitude = math.degrees(math.asin(-1 + (index + 0.5) * 2 / 9))
                for longitude in range(-180, 180, 45):
                    density, _ = msise_model(
                        datetime(2026, month, day, 12),
                        altitude,
                        latitude,
                        longitude,
                        flux,
                        flux,
                        4,
                        method="gtd7d",
                    )
                    densities.append(density[5] * 1000)  # g/cm^3 -> kg/m^3
        row[f"nrlmsise_f107_{flux}_kg_m3"] = sum(densities) / len(densities)
    rows.append(row)
    print(row, flush=True)
output = root / "results/environment_inputs/density_reference.csv"
output.parent.mkdir(parents=True, exist_ok=True)
with output.open("w", newline="") as file:
    writer = csv.DictWriter(file, fieldnames=rows[0])
    writer.writeheader()
    writer.writerows(rows)
