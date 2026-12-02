"""Import weighted debris records without inventing physical properties.

CSV columns: altitude_m, length_m, area_to_mass_m2_per_kg, count, mass_kg.
Each record can represent many objects. Mass is per object, not per record.
This supports prepared research-model population exports as well as catalogues.
"""

import numpy as np
import pandas as pd


def read_debris(path, shell_edges_m, length_edges_m, area_to_mass_edges_m2_per_kg):
    data = pd.read_csv(path)
    coordinates = data[["altitude_m", "length_m", "area_to_mass_m2_per_kg"]].to_numpy()
    bins = [shell_edges_m, length_edges_m, area_to_mass_edges_m2_per_kg]
    expected = np.histogramdd(coordinates, bins=bins, weights=data["count"])[0]
    mass = np.histogramdd(
        coordinates, bins=bins, weights=data["count"] * data["mass_kg"]
    )[0]
    counts = integer_counts(expected)
    # Preserve the per-cell mean mass when converting weighted counts to integers.
    mass = np.divide(
        mass * counts, expected, out=np.zeros_like(mass), where=expected > 0
    )
    return counts, mass


def integer_counts(expected):
    """Largest-remainder allocation; preserve the rounded population total."""
    counts = np.floor(expected).astype(np.int64)
    remainder = int(np.rint(expected.sum())) - int(counts.sum())
    order = np.argsort(-(expected - counts).ravel(), kind="stable")
    counts.ravel()[order[:remainder]] += 1
    return counts
