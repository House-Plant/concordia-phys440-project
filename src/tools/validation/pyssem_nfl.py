"""Recover verified joint populations at launch cessation for native comparisons.

CSV snapshots retain age/length marginals but omit the joint A/M distribution.
Replay only the growth phase, check the saved cutoff inventories, and cache its
joint populations. Physics and original experiment outputs are not modified.
"""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from unittest.mock import patch

import numpy as np
import pandas as pd

from tools.core.controller import controller
from tools.validation.pyssem import (
    YEAR,
    digest,
    physical_key,
    plain,
    validate_inputs,
    write_json,
)

STATE_FIELDS = (
    "active_counts",
    "derelict_counts",
    "debris_counts",
    "active_total_mass_kg",
    "derelict_total_mass_kg",
    "debris_total_mass_kg",
)


class _NoRecording:
    def __init__(self, config):
        self.config = config

    def step(self, state):
        pass


def cutoff_rows(case):
    path = Path(case["path"])
    cutoff = case["metadata"]["growth_years"] * YEAR
    for chunk in pd.read_csv(path / "simulation.csv", chunksize=3600):
        rows = chunk[chunk.time_s == cutoff]
        if len(rows):
            return rows.sort_values("shell_index").reset_index(drop=True)
    raise ValueError(f"No exact launch-cutoff snapshot in {path}")


def verify_cutoff(initial, case):
    rows = cutoff_rows(case)
    ns = initial["active_counts"].shape[0]
    np.testing.assert_array_equal(rows.shell_index, np.arange(ns))
    for population in ("active", "derelict"):
        counts = initial[f"{population}_counts"]
        np.testing.assert_array_equal(rows[f"{population}_count"], counts.sum(axis=1))
        columns = [c for c in rows if c.startswith(f"{population}_age_")]
        np.testing.assert_array_equal(rows[columns].to_numpy(), counts)
    debris = initial["debris_counts"].sum(axis=2)
    np.testing.assert_array_equal(rows.debris_count, debris.sum(axis=1))
    columns = [c for c in rows if c.startswith("debris_under_")]
    np.testing.assert_array_equal(rows[columns].to_numpy(), debris.cumsum(axis=1))
    for population in ("active", "derelict", "debris"):
        mass = initial[f"{population}_total_mass_kg"]
        axes = tuple(range(1, mass.ndim))
        np.testing.assert_allclose(
            rows[f"{population}_total_mass_kg"],
            mass.sum(axis=axes),
            rtol=1e-12,
            atol=1e-6,
        )
    return dict(
        source_case=str(case["path"]),
        seed=case["metadata"]["seed"],
        cutoff_year=case["metadata"]["growth_years"],
        shells=ns,
        counts_and_ages_exact=True,
        shell_masses_match=True,
    )


def _check_config(actual, expected):
    for name, value in expected.items():
        if plain(getattr(actual, name)) != value:
            raise ValueError(f"Saved experiment setting changed: {name}")


def recover_cutoff(case, cache):
    metadata = case["metadata"]
    validate_inputs(metadata)
    key = digest(
        {
            "physical": physical_key(metadata),
            "seed": metadata["seed"],
            "core": metadata["core_config"],
            "collision": metadata["collision_config"],
            "fragmentation": metadata["fragmentation_config"],
        }
    )
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{key}.npz"
    started = perf_counter()
    if path.exists():
        with np.load(path, allow_pickle=False) as saved:
            initial = {name: saved[name].copy() for name in STATE_FIELDS}
        check = verify_cutoff(initial, case)
        check.update(cache_hit=True, cache=str(path), wall_s=perf_counter() - started)
        return initial, check
    directory = Path(case["path"])
    with (
        patch("tools.recorder.recorder.RecorderModule", _NoRecording),
        patch("tools.acceleration.recorder.RecorderModule", _NoRecording),
    ):
        sim = controller(
            str(directory / "core_config.py"),
            seed=metadata["seed"],
            overload_sourcesink_config_path=str(directory / "growth_config.py"),
            overload_collision_config_path=str(directory / "collision_config.py"),
            overload_fragmentation_config_path=str(
                directory / "fragmentation_config.py"
            ),
            overload_recorder_config_path=str(directory / "recorder_config.py"),
        )
    for actual, expected in [
        (sim.config, metadata["core_config"]),
        (sim.sourcesink.config, metadata["growth_config"]),
        (sim.collision.config, metadata["collision_config"]),
        (sim.fragmentation.config, metadata["fragmentation_config"]),
        (sim.atmosphere.config, metadata["atmosphere_config"]),
    ]:
        _check_config(actual, expected)
    try:
        sim.run(metadata["growth_years"] * YEAR)
        initial = {name: getattr(sim.state, name).copy() for name in STATE_FIELDS}
        check = verify_cutoff(initial, case)
        with NamedTemporaryFile(dir=cache, suffix=".npz", delete=False) as file:
            temporary = Path(file.name)
            np.savez_compressed(file, **initial)
        temporary.replace(path)
        write_json(path.with_suffix(".json"), check)
    finally:
        executor = getattr(sim.fragmentation, "_executor", None)
        if executor is not None:
            executor.shutdown()
    check.update(cache_hit=False, cache=str(path), wall_s=perf_counter() - started)
    return initial, check


def prepare_cutoff(group, cache):
    cases = group["cases"]
    if not cases or group["metadata"]["growth_years"] <= 0:
        raise ValueError(
            "Launch-cutoff references require completed growth experiments"
        )
    seeds = [case["metadata"]["seed"] for case in cases]
    variants = {case["metadata"].get("variant", "baseline") for case in cases}
    if len(set(seeds)) != len(seeds) or len(variants) != 1:
        raise ValueError(
            "Cutoff initialization requires one coherent realization ensemble"
        )
    totals, checks = {}, []
    for index, case in enumerate(cases):
        initial, check = recover_cutoff(case, cache)
        for name, values in initial.items():
            totals[name] = totals.get(name, np.zeros_like(values, dtype=float)) + values
        checks.append(check)
        print(
            json.dumps(
                dict(
                    stage="cutoff_recovered",
                    completed=index + 1,
                    realizations=len(cases),
                    **check,
                )
            ),
            flush=True,
        )
    mean = {name: values / len(cases) for name, values in totals.items()}
    # Native species have one fixed mass across all shells. A joint-bin pooled
    # mass preserves total initial debris mass without creating hundreds of
    # nearly identical native species from shell-dependent cratered-cell masses.
    counts = mean["debris_counts"].sum(axis=0)
    masses = mean["debris_total_mass_kg"].sum(axis=0)
    reference = np.asarray(
        group["metadata"]["core_config"]["debris_mass_kg"], dtype=float
    )
    mean["debris_species_mass_kg"] = np.divide(
        masses, counts, out=reference.copy(), where=counts > 0
    )
    report = dict(
        protocol="launch_cutoff_ensemble_mean",
        start_year=group["metadata"]["growth_years"],
        realizations=len(cases),
        seeds=seeds,
        source_cases=[case["path"] for case in cases],
        reconstruction_checks=checks,
        debris_mass_grouping="One pooled mean mass per occupied length/A-to-M cell across shells; total debris mass preserved",
        age_mapping="Age histograms are retained in the snapshot and collapsed by native exponential PMD",
        intact_mass_mapping="Native active/PMD-receiver mass remains the original representative satellite mass",
    )
    return mean, report
