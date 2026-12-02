"""Extract vector data from ESA report 10.1, Figure 2.9 (printed page 31).

Run: uv run --no-project --with pymupdf python scripts/extract_esa_profiles.py PDF
Source URL and SHA-256 are recorded in data/raw/esa/README.md.
PyMuPDF is needed only to reproduce this extraction, not to run the simulation.
"""

import csv
import sys
from pathlib import Path

import pymupdf

page = pymupdf.open(sys.argv[1])[30]
drawings = page.get_drawings()


def vertices(index):
    lines = drawings[index]["items"]
    return [lines[0][1]] + [line[2] for line in lines]


# Figure tick/grid coordinates in PDF points. x: 250 and 500 km;
# y: 10^-8 and 10^-7 km^-3. Each vertex is a 25 km bin centre.
x250 = (223.794677734375 + 235.2870635986328) / 2
x500 = (250.04576110839844 + 261.5381774902344) / 2
y8, y7 = 657.387939453125, 618.24853515625
profiles = [vertices(index) for index in (196, 197, 195)]
destination = Path(__file__).resolve().parents[1] / "data/raw/esa/leo_density_2026.csv"
with destination.open("w", newline="") as output:
    writer = csv.writer(output)
    writer.writerow(
        [
            "altitude_lower_km",
            "altitude_upper_km",
            "above_1cm_km3",
            "above_10cm_km3",
            "above_10cm_non_manoeuvrable_km3",
        ]
    )
    for points in zip(*profiles, strict=True):
        centre = round(250 + (points[0].x - x250) * 250 / (x500 - x250), 1)
        densities = [10 ** (-8 + (y8 - point.y) / (y8 - y7)) for point in points]
        writer.writerow([centre - 12.5, centre + 12.5, *densities])
