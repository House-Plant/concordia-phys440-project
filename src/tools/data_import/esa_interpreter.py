"""Public MASTER density profiles supplement the catalogue's >=10 cm objects.

The 1--10 cm profile is published; the 1--10 mm profile is a scaled approximation.
See data/raw/esa/README.md for coverage, units, and modelling limitations.
"""

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from tools.data_import import satcat_interpreter
from tools.data_import.population_interpreter import integer_counts
from tools.fragmentation.fragmentation import FragmentationModule

PROFILE_PATH = Path(__file__).resolve().parents[3] / "data/raw/esa/leo_density_2026.csv"
# MASTER-8, February 2026: 230 million 1--10 mm / 1.5 million 1--10 cm globally.
# https://sdup.esoc.esa.int/discosweb/statistics/ (updated 17 November 2026).
# Assumption: both decades share the published 1--10 cm altitude profile.
# This scales LOCAL densities; it does not place the global total into LEO.
MILLIMETRE_TO_CENTIMETRE_RATIO = 230e6 / 1.5e6


def read_debris_background(
    path,
    shell_edges_m,
    length_edges_m,
    area_to_mass_edges_m2_per_kg,
    earth_radius_m=6371000.0,
    millimetre_to_centimetre_ratio=MILLIMETRE_TO_CENTIMETRE_RATIO,
):
    """Integrate the differential 1--10 cm density over overlapping shell volumes.

    Within each size decade, use the NASA SBM exponent -1.71 and conditional
    area-to-mass law: https://doi.org/10.1016/S0273-1177(01)00423-9.
    These fresh-fragment distributions approximate the surviving population;
    they are closure assumptions, not joint physical measurements from MASTER.
    """
    data = pd.read_csv(path)
    lower = np.maximum(
        shell_edges_m[:-1, None], data.altitude_lower_km.to_numpy() * 1000
    )
    upper = np.minimum(
        shell_edges_m[1:, None], data.altitude_upper_km.to_numpy() * 1000
    )
    volume_km3 = (
        4
        * np.pi
        / 3
        * np.maximum((earth_radius_m + upper) ** 3 - (earth_radius_m + lower) ** 3, 0)
        / 1e9
    )
    differential_density = data.above_1cm_km3 - data.above_10cm_km3
    shell_counts = volume_km3 @ differential_density.to_numpy()

    # Quadrature over log-size captures the correlation between size and A/M.
    model = FragmentationModule(SimpleNamespace(print_summary_at_exit=False))
    joint = np.zeros((len(length_edges_m) - 1, len(area_to_mass_edges_m2_per_kg) - 1))
    counts = np.zeros((len(shell_counts), *joint.shape), dtype=np.int64)
    for minimum, maximum, scale in (
        (0.001, 0.01, millimetre_to_centimetre_ratio),
        (0.01, 0.1, 1.0),
    ):
        joint[:] = 0
        normalizer = minimum**-1.71 - maximum**-1.71
        for index, (low, high) in enumerate(
            zip(length_edges_m[:-1], length_edges_m[1:])
        ):
            low, high = max(low, minimum), min(high, maximum)
            if high <= low:
                continue
            edges = np.geomspace(low, high, 65)
            weights = (edges[:-1] ** -1.71 - edges[1:] ** -1.71) / normalizer
            for length, weight in zip(np.sqrt(edges[:-1] * edges[1:]), weights):
                joint[index] += weight * model.area_to_mass_bin_probabilities(
                    length, area_to_mass_edges_m2_per_kg
                )
        counts += integer_counts(
            scale * shell_counts[:, None, None] * joint[None, :, :]
        )
    return counts


def read_satcat(path, **grid):
    """Keep catalogue large objects and add disjoint millimetre/centimetre debris."""
    state = satcat_interpreter.read_satcat(path, **grid)
    state["debris_counts"] += read_debris_background(
        PROFILE_PATH,
        state["shell_edges_m"],
        state["length_edges_m"],
        state["area_to_mass_edges_m2_per_kg"],
    )
    return state
