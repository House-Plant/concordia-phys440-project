"""Compiled individual-event collision and mass-corrected breakup sampling.

SSA: Gillespie (1977), https://doi.org/10.1021/j100540a008 .
SBM: Johnson et al. (2001), https://doi.org/10.1016/S0273-1177(01)00423-9 ;
Krisko (2011), https://orbitaldebris.jsc.nasa.gov/quarterly-news/pdfs/odqnv15i4.pdf .

No fastmath. Integer counts use int64 and rates use float64. The collision
sampler is conditional on separately updated sources, fragmentation and drag;
individual sampling does not establish continuous-dynamics convergence.
"""

import math

import numpy as np
from numba import njit


@njit(cache=True)
def grouped_collisions(coefficients, counts, nq, dt, rng, consumed):
    """Exact SSA lumping: A/M bins of one length share a collision radius.

    Choose length classes first, then participants proportional to their counts,
    without replacement. This is the same channel law, with fewer propensities.
    It relies on identical coefficients INCLUDING avoidance within a length
    group. A future A/M-dependent radius/tracking law would invalidate lumping.
    Algebraic basis: sum of within/between-bin unordered pairs is N*(N-1)/2.
    """
    ns, ne = counts.shape
    ng = 2 + (ne - 2) // nq
    nc = ne * (ne + 1) // 2
    tally = np.zeros((ns, nc), np.int64)
    order = np.empty((ns, nc), np.int64)
    used = np.zeros(ns, np.int64)
    for shell in range(ns):
        remaining = counts[shell].copy()
        group_counts = np.empty(ng, np.int64)
        group_counts[:2] = remaining[:2]
        for g in range(2, ng):
            group_counts[g] = remaining[2 + (g - 2) * nq : 2 + (g - 1) * nq].sum()
        elapsed = 0.0
        rates = np.empty((ng, ng))
        while elapsed < dt:
            total = 0.0
            for i in range(ng):
                for j in range(i, ng):
                    a, b = float(group_counts[i]), float(group_counts[j])
                    rate = (a * (a - 1) / 2 if i == j else a * b) * coefficients[
                        shell, i, j
                    ]
                    rates[i, j] = rate
                    total += rate
            if total <= 0:
                break
            elapsed += rng.exponential(1.0 / total)
            if elapsed >= dt:
                break
            draw = rng.random() * total
            cumulative = 0.0
            gi = gj = 0
            found = False
            for i in range(ng):
                for j in range(i, ng):
                    cumulative += rates[i, j]
                    if draw < cumulative:
                        gi, gj = i, j
                        found = True
                        break
                if found:
                    break
            chosen = np.empty(2, np.int64)
            for t, g in enumerate((gi, gj)):
                if g < 2:
                    index = g
                else:
                    offset = 2 + (g - 2) * nq
                    draw = rng.random() * group_counts[g]
                    cumulative = 0
                    index = offset + nq - 1
                    for q in range(nq):
                        cumulative += remaining[offset + q]
                        if draw < cumulative:
                            index = offset + q
                            break
                chosen[t] = index
                remaining[index] -= 1
                group_counts[g] -= 1
            i, j = min(chosen), max(chosen)
            # Both were temporarily reserved to choose distinct participants.
            # Restore surviving targets only in the explicitly enabled policy.
            for t, g in enumerate((gi, gj)):
                index, other = chosen[t], chosen[1 - t]
                if not consumed[shell, index, other]:
                    remaining[index] += 1
                    group_counts[g] += 1
            k = i * ne - i * (i - 1) // 2 + j - i
            if tally[shell, k] == 0:
                order[shell, used[shell]] = k
                used[shell] += 1
            tally[shell, k] += 1
    return tally, order, used


@njit(cache=True)
def multinomial(rng, number, probabilities, out):
    """Conditional binomials with p_i/sum(remaining p): multinomial identity.

    Float64 subtraction can round vanishing remaining probabilities to zero;
    this and RNG draw order are the precision differences, not a Poisson fit.
    """
    probability_left = probabilities.sum()
    left = number
    for k in range(len(probabilities) - 1):
        if left == 0:
            out[k:] = 0
            return
        p = probabilities[k] / probability_left if probability_left > 0 else 0.0
        draw = 0 if p <= 0 else (left if p >= 1 else rng.binomial(left, p))
        out[k] = draw
        left -= draw
        probability_left -= probabilities[k]
    out[-1] = left


@njit(cache=True)
def table_multinomial(rng, number, probabilities, out, cdfs, ids):
    if cdfs.size == 0 or number >= cdfs.shape[1]:
        multinomial(rng, number, probabilities, out)
        return
    left = number
    for k in range(len(probabilities) - 1):
        if left == 0:
            out[k:] = 0
            return
        # Search a precomputed exact CDF. Zero/one probabilities consume no RNG.
        row = cdfs[ids[k], left]
        if row[0] >= 1:
            draw = 0
        elif row[left - 1] == 0:
            draw = left
        else:
            uniform = rng.random()
            low, high = 0, left
            while low < high:
                middle = (low + high) // 2
                if uniform < row[middle]:
                    high = middle
                else:
                    low = middle + 1
            draw = low
        out[k] = draw
        left -= draw
    out[-1] = left


@njit(cache=True)
def trim_cloud(cloud, masses, mass_budget, order):
    """Default discrete heaviest-first correction motivated by Krisko (SBM).

    Per-bin representative masses and removal of whole objects approximate the
    continuous size/mass cloud; rounding near a mass boundary can change one
    removed object. This reproduces the default's chosen correction rule.
    """
    total_mass = 0.0
    for length_bin in range(cloud.shape[0]):
        for q in range(cloud.shape[1]):
            total_mass += cloud[length_bin, q] * masses[length_bin, q]
    removed = 0
    if total_mass > mass_budget:
        excess = total_mass - mass_budget
        removed_mass = 0.0
        for k in range(len(order)):
            length_bin, q = order[k]
            cell_count = cloud[length_bin, q]
            cell_mass = cell_count * masses[length_bin, q]
            if removed_mass + cell_mass < excess:
                cloud[length_bin, q] = 0
                removed += cell_count
                removed_mass += cell_mass
            else:
                left = excess - removed_mass
                number = min(cell_count, math.ceil(left / masses[length_bin, q]))
                cloud[length_bin, q] -= number
                removed += number
                removed_mass += number * masses[length_bin, q]
                break
        total_mass -= removed_mass
    return removed, total_mass


@njit(cache=True)
def balance_cloud(cloud, masses, mass_budget, order, cumulative, top_bin, rng):
    """Default Krisko-motivated removal and residual deposition (SBM above).

    Stochastic rounding has the requested mass IN EXPECTATION, not per cloud.
    Depositing into representative cells and assigning A/M tails to end cells
    retains the default's grid approximation to large remnant properties.
    """
    removed, total_mass = trim_cloud(cloud, masses, mass_budget, order)
    missing = mass_budget - total_mass
    added = 0
    if missing > 0.0:
        chosen_length = 0
        selected_q = 0
        # Draw for every length even when it doesn't fit, as in the reference.
        for length_bin in range(top_bin + 1):
            uniform = rng.random() * cumulative[length_bin, -1]
            q = 0
            while q < cumulative.shape[1] - 1 and cumulative[length_bin, q] <= uniform:
                q += 1
            if length_bin == 0 or masses[length_bin, q] <= missing:
                chosen_length, selected_q = length_bin, q
        expected = missing / masses[chosen_length, selected_q]
        added = math.floor(expected)
        if rng.random() < expected - added:
            added += 1
        cloud[chosen_length, selected_q] += added
    return removed, added


@njit(cache=True)
def breakups(
    expected,
    probabilities,
    cumulative,
    masses,
    order,
    events,
    mass_budget,
    top_bin,
    fixed,
    conserve,
    clip,
    rng,
    cdfs,
    length_ids,
    area_ids,
):
    """Individual-event default SBM draws and mass correction (SBM above).

    Fixed total uses unbiased stochastic rounding then multinomials; Poisson
    mode uses independent length-bin draws, exactly the configured distinction.
    This preserves the default sampler law within floating precision, but its
    representative cells/parent caps do not resolve a continuous fragment cloud.
    """
    result = np.zeros(masses.shape, np.int64)
    cloud = np.empty(masses.shape, np.int64)
    per_length = np.empty(len(expected), np.int64)
    total_expected = expected.sum()
    largest = removed = added = 0
    if total_expected <= 0:
        return result, largest, removed, added
    length_p = expected / total_expected
    whole = math.floor(total_expected)
    for _ in range(events):
        if fixed:
            total = whole + int(rng.random() < total_expected - whole)
            table_multinomial(rng, total, length_p, per_length, cdfs, length_ids)
        else:
            for length_bin in range(len(expected)):
                per_length[length_bin] = rng.poisson(expected[length_bin])
        for length_bin in range(len(expected)):
            if per_length[length_bin] == 0:
                cloud[length_bin, :] = 0
                continue
            if clip:
                table_multinomial(
                    rng,
                    per_length[length_bin],
                    probabilities[length_bin],
                    cloud[length_bin],
                    cdfs,
                    area_ids[length_bin],
                )
            else:
                row = np.empty(probabilities.shape[1] + 1)
                row[:-1] = probabilities[length_bin]
                row[-1] = max(0.0, 1.0 - probabilities[length_bin].sum())
                draws = np.empty(len(row), np.int64)
                multinomial(rng, per_length[length_bin], row, draws)
                cloud[length_bin] = draws[:-1]
        if conserve:
            r, a = balance_cloud(
                cloud, masses, mass_budget, order, cumulative, top_bin, rng
            )
            removed += r
            added += a
        largest = max(largest, cloud.sum())
        result += cloud
    return result, largest, removed, added
