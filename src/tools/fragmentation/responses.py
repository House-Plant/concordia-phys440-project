"""Numerical moments of the SAME mass-corrected NASA breakup sampler.

Only high-multiplicity clouds below the configured mass limit use these responses. Rare/large
breakups keep the individual-event algorithm. Grid spacing, Monte Carlo sample
count and calibration seed are explicit convergence controls, not physical fits.

The response is conditional on a fixed parent cap/reference mass and the shared
SBM grid, not on launches or avoidance. Active disabling is never approximated
here. Physical citations live in fragmentation.py; the conditional expectation
and deterministic-mixture importance sampling basis is documented in kernels.py
(Veach & Guibas 1995, https://doi.org/10.1145/218380.218498).

Precision losses: finite self-normalized Monte Carlo calibration, interpolation
between mass nodes, and PSD projection of estimated covariance. Cached errors
persist across runs; changing only the simulation seed does not measure them.
Increase resolution/sample count and vary response_seed to test convergence.
"""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from .binomial_tables import prepare
from tools.core.compiled_kernels import response_moments


def prepare_responses(
    model, state, resolution=64, samples=32768, seed=731, mass_limit=0.01
):
    lower, upper = -22 * resolution, int(np.ceil(np.log2(mass_limit))) * resolution
    # Project domain choice: outside this lower range, process events individually.
    # Log-spaced nodes resolve many orders of magnitude; INTERPOLATION is linear
    # in mass (kernels.aggregate_response) to preserve expected mass closure.
    allowed = int(
        np.flatnonzero(state.debris_mass_kg.min(axis=1) <= 2.0 ** (upper / resolution))[
            -1
        ]
    )
    keys = []
    caps = []
    for weights, top in zip(model._pair_weights, model._tops):
        # Residuals cannot enter cells heavier than the largest grid mass.
        key = (tuple(weights), min(int(top), allowed))
        if key not in keys:
            keys.append(key)
        caps.append(keys.index(key))
    digest = hashlib.sha256()
    for value in (
        state.debris_mass_kg,
        model.area_to_mass_probabilities,
        model._pair_weights,
        model._tops,
    ):
        digest.update(repr((value.shape, value.dtype.str)).encode())
        digest.update(value.tobytes())
    digest.update(
        repr(
            (
                resolution,
                samples,
                seed,
                model.fragment_count_sampling,
                model.mass_exponent,
                "rao-is-v2",
            )
        ).encode()
    )
    if mass_limit != 0.01:
        digest.update(repr(mass_limit).encode())
    path = Path("results/benchmarks") / ("response_" + digest.hexdigest()[:20] + ".npz")
    if path.exists():
        with np.load(path) as data:
            return data["means"], data["factors"], np.asarray(caps), lower, resolution
    shape = (len(keys), upper - lower + 1, state.debris_mass_kg.size + 2)
    means = np.zeros(shape)
    factors = np.zeros((*shape, shape[-1]))
    errors = np.zeros(shape)
    preparations = [
        prepare(np.asarray(weights)[None], model.area_to_mass_probabilities)
        for weights, top in keys
    ]

    def calculate(job):
        cap, node = job
        weights, top = keys[cap]
        mass = 2.0 ** ((node + lower) / resolution)
        cdfs, length_ids, area_ids = preparations[cap]
        rng = np.random.default_rng(np.random.SeedSequence([seed, cap, node]))
        expected = np.asarray(weights) * mass**model.mass_exponent
        probabilities = model.area_to_mass_probabilities
        rare = []
        proposals = []
        for length_bin in range(len(expected)):
            for q, probability in enumerate(probabilities[length_bin]):
                if (
                    expected[length_bin] > 0
                    and 0 < probability < 0.02
                    and expected[length_bin] * probability < 0.25
                    and state.debris_mass_kg[length_bin, q] <= mass
                ):
                    # Proposal thresholds (0.02/0.25 and target expected count 2)
                    # are variance-reduction heuristics, not physical cutoffs.
                    # Density-ratio weighting restores the original target law
                    # asymptotically; self-normalization retains finite-N bias.
                    proposal = probabilities.copy()
                    probability_new = min(0.5, 2 / max(1.0, expected[length_bin]))
                    if probability_new <= probability:
                        continue
                    proposal[length_bin] *= (1 - probability_new) / (1 - probability)
                    proposal[length_bin, q] = probability_new
                    rare.append((length_bin, q))
                    proposals.append(proposal)
        mean, covariance, sem = response_moments(
            expected,
            model.area_to_mass_probabilities,
            np.asarray(proposals).reshape(-1, *probabilities.shape),
            model.area_to_mass_cumulative,
            state.debris_mass_kg,
            model._order,
            top,
            model.fragment_count_sampling == "fixed",
            rng,
            cdfs,
            length_ids[0],
            area_ids,
            samples,
            mass,
            np.asarray(rare, dtype=np.int64).reshape(-1, 2),
        )
        if not np.isclose(
            mean[:-2] @ state.debris_mass_kg.ravel(), mass, rtol=1e-9, atol=1e-15
        ):
            raise ArithmeticError("Conditional breakup response lost expected mass")
        values, vectors = np.linalg.eigh(covariance)
        means[cap, node] = mean
        errors[cap, node] = sem
        # A covariance must be PSD. Clip negative estimated/roundoff eigenvalues
        # to zero; this changes the estimated covariance, not the response mean.
        # The factor is non-unique: interpolate covariance, NEVER eigenvectors.
        factors[cap, node] = vectors * np.sqrt(np.maximum(values, 0))

    jobs = [
        (cap, node) for cap in range(len(keys)) for node in range(upper - lower + 1)
    ]
    print(
        f"Calibrating bulk responses: {len(jobs)} nodes x {samples} breakups",
        flush=True,
    )
    # Compile before entering worker threads; each node has its own RNG.
    calculate(jobs[0])
    with ThreadPoolExecutor(max_workers=4) as pool:
        for _ in pool.map(calculate, jobs[1:]):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".npz", delete=False) as file:
        temporary = Path(file.name)
        np.savez_compressed(file, means=means, factors=factors, mean_sem=errors)
    temporary.replace(path)
    return means, factors, np.asarray(caps), lower, resolution
