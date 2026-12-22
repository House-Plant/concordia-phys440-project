"""Compiled conditional event sampling, plus explicitly approximate bulk paths.

Numerical sources used below:
SSA: Gillespie (1977), https://doi.org/10.1021/j100540a008 .
TAU: Gillespie (2001), https://doi.org/10.1063/1.1378322 ;
Cao, Gillespie & Petzold (2006), https://doi.org/10.1063/1.2159468 .
MIS: Veach & Guibas (1995), https://doi.org/10.1145/218380.218498 .
SBM: Johnson et al. (2001), https://doi.org/10.1016/S0273-1177(01)00423-9 ;
Krisko (2011), https://orbitaldebris.jsc.nasa.gov/quarterly-news/pdfs/odqnv15i4.pdf .
Our moment closure, exposure guard and cutoffs are project approximations; these
papers supply the mathematical/physical basis, not validation of our settings.

No fastmath: mass accounting and probability comparisons use float64 IEEE
arithmetic. Integer inventories use int64 (finite range). Huge pair counts/rates
are converted to float64 and lose integer unit precision above 2**53; cumulative
propensities can lose extremely small channels. Conditional exactness below
always means up to these numerical limits and the default's histogram model.
"""

import math

import numpy as np
from numba import njit


@njit(cache=True)
def collision_events(
    channels, coefficients, counts, dt, rng, consumed=None, first_times=None
):
    """Gillespie direct SSA for the fixed in-step inventory/reservation model.

    Exponential waiting times and rate-proportional channel selection follow
    SSA above. Source, fragments and drag are applied in separate controller
    stages, so new fragments do not immediately join this SSA. Updating only
    adjacent propensities is exact algebra for the pair-count rate functions.
    """
    remaining = counts.copy()
    tally = np.zeros(len(channels), np.int64)
    order = np.empty(len(channels), np.int64)
    used = 0
    rates = np.empty(len(channels))
    adjacent = np.empty((len(counts), len(channels)), np.int64)
    degrees = np.zeros(len(counts), np.int64)
    for k in range(len(channels)):
        i, j = channels[k]
        a, b = float(remaining[i]), float(remaining[j])
        rates[k] = (a * (a - 1) / 2 if i == j else a * b) * coefficients[k]
        adjacent[i, degrees[i]] = k
        degrees[i] += 1
        if i != j:
            adjacent[j, degrees[j]] = k
            degrees[j] += 1
    elapsed = 0.0
    while elapsed < dt:
        total = rates.sum()
        if total <= 0:
            break
        elapsed += rng.exponential(1.0 / total)
        if elapsed >= dt:
            break
        draw = rng.random() * total
        cumulative = 0.0
        selected = 0
        for k in range(len(channels)):
            cumulative += rates[k]
            if draw < cumulative:
                selected = k
                break
        if tally[selected] == 0:
            order[used] = selected
            used += 1
            if first_times is not None:
                first_times[selected] = elapsed
        tally[selected] += 1
        i, j = channels[selected]
        if consumed is None or consumed[i, j]:
            remaining[i] -= 1
        if consumed is None or consumed[j, i]:
            remaining[j] -= 1
        for which in range(2):
            entity = i if which == 0 else j
            if which == 1 and i == j:
                continue
            if consumed is not None and not consumed[entity, j if which == 0 else i]:
                continue
            for position in range(degrees[entity]):
                k = adjacent[entity, position]
                left, right = channels[k]
                a, b = float(remaining[left]), float(remaining[right])
                rates[k] = (a * (a - 1) / 2 if left == right else a * b) * coefficients[
                    k
                ]
    return tally, order[:used]


@njit(cache=True)
def leaped_collisions(
    channels, coefficients, counts, dt, rng, consumed, exposure, epsilon, minimum
):
    """Poisson tau leaps for abundant channels; SSA for critical populations.

    Sum expected depletion across competing channels, including cratered target
    mass. Expected leaped exposure is bounded by epsilon of each inventory/mass
    pool; this does not bound realized Poisson fluctuations or total model error.
    Active satellites are always handled by SSA. Infeasible draws fall back to
    SSA rather than clipping event counts.

    Basis: TAU above, but this is NOT Cao et al.'s full adaptive drift/variance
    algorithm. We split leaped channels from SSA over the same outer dt, losing
    their continuous competition/feedback. Bulk first arrivals below are sampled
    from frozen-rate Poisson channels, not from the evolving joint SSA. Minimum
    events and epsilon are empirical controls requiring convergence checks.
    """
    ns, nc = coefficients.shape
    tally = np.zeros((ns, nc), np.int64)
    order = np.empty((ns, nc), np.int64)
    used = np.zeros(ns, np.int64)
    bulk_total = 0
    for shell in range(ns):
        means = np.zeros(nc)
        bulk = np.zeros(nc, np.bool_)
        usage = np.zeros(counts.shape[1])
        for k in range(nc):
            i, j = channels[k]
            a, b = float(counts[shell, i]), float(counts[shell, j])
            means[k] = (
                (a * (a - 1) / 2 if i == j else a * b) * coefficients[shell, k] * dt
            )
            bulk[k] = i > 0 and j > 0 and means[k] >= minimum
        for _ in range(2):
            usage[:] = 0
            for k in range(nc):
                if bulk[k]:
                    i, j = channels[k]
                    usage[i] += means[k] * exposure[shell, i, j]
                    usage[j] += means[k] * exposure[shell, j, i]
            for k in range(nc):
                i, j = channels[k]
                if (
                    usage[i] > epsilon * counts[shell, i]
                    or usage[j] > epsilon * counts[shell, j]
                ):
                    bulk[k] = False
        remaining = counts[shell].copy()
        sparse = coefficients[shell].copy()
        for k in range(nc):
            if bulk[k]:
                n = rng.poisson(means[k])
                tally[shell, k] = n
                i, j = channels[k]
                if consumed[shell, i, j]:
                    remaining[i] -= n
                if consumed[shell, j, i]:
                    remaining[j] -= n
                sparse[k] = 0
        if np.any(remaining < 0):
            # Protect inventory feasibility. Rejecting and resampling the SSA
            # path is not a proven unbiased post-leap bridge; it can condition
            # the result when rejection is appreciable. Tighten dt/epsilon then.
            tally[shell] = 0
            remaining = counts[shell].copy()
            sparse = coefficients[shell].copy()
        else:
            bulk_total += tally[shell].sum()
        live = np.zeros(nc, np.bool_)
        for k in range(nc):
            i, j = channels[k]
            live[k] = (
                sparse[k] > 0
                and remaining[i] > 0
                and remaining[j] > 0
                and (i != j or remaining[i] > 1)
            )
        # Inventories only decrease inside this sampler: a zero-rate channel
        # cannot become active later. Do not scan empty bins on every SSA event.
        nonzero = np.flatnonzero(live)
        first_times = np.full(len(nonzero), np.inf)
        exact, sequence = collision_events(
            channels[nonzero],
            sparse[nonzero],
            remaining,
            dt,
            rng,
            consumed[shell],
            first_times,
        )
        times = np.full(nc, np.inf)
        for k in range(nc):
            if tally[shell, k]:
                # Conditional first arrival for leaped, constant-rate channels.
                times[k] = -dt * np.expm1(np.log(rng.random()) / tally[shell, k])
        for position, k in enumerate(nonzero):
            tally[shell, k] += exact[position]
            # Preserve the actual SSA ordering for all individually sampled
            # channels, including active hits and other critical populations.
            times[k] = first_times[position]
        for k in np.argsort(times):
            if np.isfinite(times[k]):
                order[shell, used[shell]] = k
                used[shell] += 1
    return tally, order, used, bulk_total


@njit(cache=True)
def all_collisions(channels, coefficients, counts, dt, rng):
    tally = np.zeros(coefficients.shape, np.int64)
    order = np.empty(coefficients.shape, np.int64)
    used = np.zeros(len(counts), np.int64)
    for shell in range(len(counts)):
        t, o = collision_events(channels, coefficients[shell], counts[shell], dt, rng)
        tally[shell] = t
        used[shell] = len(o)
        order[shell, : len(o)] = o
    return tally, order, used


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
def residual_moments(missing, masses, probabilities, top, mean, second):
    """Integrate residual A/M selection and stochastic rounding analytically.

    This retains rare large-fragment probabilities even when a finite calibration
    sample would never draw that fragment. Only one cell receives a deposit.
    Basis: law of total expectation/variance applied to balance_cloud's
    categorical choice and stochastic rounding (conditional-expectation variance
    reduction). This analytic marginalization adds no distribution fit.
    """
    mean[:] = 0
    second[:] = 0
    if missing <= 0:
        return
    no_higher = 1.0
    nq = masses.shape[1]
    for length_bin in range(top, -1, -1):
        fit_probability = 0.0
        normalization = probabilities[length_bin].sum()
        for q in range(nq):
            probability = probabilities[length_bin, q] / normalization
            if length_bin == 0 or masses[length_bin, q] <= missing:
                selection = no_higher * probability
                expected = missing / masses[length_bin, q]
                whole = math.floor(expected)
                fraction = expected - whole
                index = length_bin * nq + q
                mean[index] = selection * expected
                second[index] = selection * (whole * whole + (2 * whole + 1) * fraction)
                fit_probability += probability
        no_higher *= max(0.0, 1 - fit_probability)
    mean[-1] = mean[:-2].sum()


@njit(cache=True, nogil=True)
def response_moments(
    expected,
    probabilities,
    proposals,
    cumulative,
    masses,
    order,
    top,
    fixed,
    rng,
    cdfs,
    length_ids,
    area_ids,
    samples,
    budget,
    rare_cells,
):
    """Conditional moments and bounded mixture importance sampling.

    Analytically integrate residual deposits, rather than losing rare fragments
    to finite Monte Carlo sampling. Dedicated strata resolve rare pre-correction
    A/M cells. The original physical sampler is unchanged.
    Basis: deterministic-mixture MIS/balance weighting (MIS above), followed by
    SELF-NORMALIZED weighted means/second moments. The normalization introduces
    finite-sample bias; SEM estimates calibration noise, not interpolation bias
    or global forecast error. A reused cache keeps that calibration error fixed
    across simulation seeds. Residual choices are integrated analytically above.
    """
    size = masses.size + 2
    rare_count = len(rare_cells)
    if rare_count:
        samples = ((samples + 2 * rare_count - 1) // (2 * rare_count)) * (
            2 * rare_count
        )
    first = np.zeros(size)
    joint = np.zeros((size, size))
    weighted_first = np.zeros(size)
    weighted_second = np.zeros(size)
    delta = np.zeros(size)
    mean = np.zeros(size)
    second = np.zeros(masses.size)
    empty = np.empty((0, 0, 0))
    log_rare = np.empty(rare_count)
    log_other = np.empty(rare_count)
    for r in range(rare_count):
        length_bin, q = rare_cells[r]
        p0, p1 = probabilities[length_bin, q], proposals[r, length_bin, q]
        log_rare[r] = math.log(p1 / p0)
        log_other[r] = math.log((1 - p1) / (1 - p0))
    normalizer = squared_weights = 0.0
    for k in range(samples):
        use_proposal = rare_count > 0 and k >= samples // 2
        component = (k - samples // 2) % rare_count if use_proposal else 0
        p = proposals[component] if use_proposal else probabilities
        tables = empty if use_proposal else cdfs
        cloud, _, _, _ = breakups(
            expected,
            p,
            cumulative,
            masses,
            order,
            1,
            budget,
            top,
            fixed,
            False,
            True,
            rng,
            tables,
            length_ids,
            area_ids,
        )
        density = 0.0
        overflow = False
        for r in range(rare_count):
            length_bin, q = rare_cells[r]
            n = cloud[length_bin].sum()
            rare = cloud[length_bin, q]
            ratio = rare * log_rare[r] + (n - rare) * log_other[r]
            if ratio > 700:
                overflow = True
                break
            density += math.exp(ratio)
        weight = (
            0.0
            if overflow
            else (2.0 / (1.0 + density / rare_count) if rare_count else 1.0)
        )
        normalizer += weight
        squared_weights += weight * weight
        removed, mass = trim_cloud(cloud, masses, budget, order)
        residual_moments(budget - mass, masses, probabilities, top, delta, second)
        mean[:-2] = cloud.ravel() + delta[:-2]
        mean[-2], mean[-1] = removed, delta[-1]
        for i in range(size):
            first[i] += weight * mean[i]
            weighted_first[i] += weight * weight * mean[i]
            weighted_second[i] += weight * weight * mean[i] * mean[i]
            for j in range(size):
                joint[i, j] += weight * (mean[i] * mean[j] - delta[i] * delta[j])
        for cell in range(masses.size):
            value = weight * second[cell]
            joint[cell, cell] += value
            joint[cell, -1] += value
            joint[-1, cell] += value
            joint[-1, -1] += value
    mean = first / normalizer
    covariance = joint / normalizer - np.outer(mean, mean)
    sem = (
        np.sqrt(
            np.maximum(
                0.0,
                weighted_second
                - 2 * mean * weighted_first
                + mean * mean * squared_weights,
            )
        )
        / normalizer
    )
    return mean, covariance, sem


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


@njit(cache=True, nogil=True)
def response_samples(
    expected,
    probabilities,
    cumulative,
    masses,
    order,
    top,
    fixed,
    rng,
    cdfs,
    length_ids,
    area_ids,
    samples,
    budget,
):
    output = np.empty((samples, masses.size + 2))
    for k in range(samples):
        cloud, biggest, removed, added = breakups(
            expected,
            probabilities,
            cumulative,
            masses,
            order,
            1,
            budget,
            top,
            fixed,
            True,
            True,
            rng,
            cdfs,
            length_ids,
            area_ids,
        )
        output[k, : masses.size] = cloud.ravel()
        output[k, -2], output[k, -1] = removed, added
    return output


@njit(cache=True)
def nonnegative_count(rng, mean, variance):
    """Integer marginal with the calibrated mean and feasible variance.

    Rare emissions may arrive in large bursts, so an ordinary Poisson draw
    would underestimate their variance. Compound Poisson marks are adjacent
    integers; underdispersed counts use mixtures with the same conditional mean.
    Basis is moment algebra: for X=sum_{1..Poisson(lambda)} J,
    E[X]=lambda*E[J], Var[X]=lambda*E[J**2]. Adjacent marks or equal-mean binomial
    mixtures solve these two identities. This project closure does NOT retain
    the original full law, skewness, tail probabilities or cross-cell dependence.
    An integer mean's fractional part f imposes Var>=f*(1-f); we enforce that
    floor, so a smaller requested variance cannot be preserved exactly.
    """
    if mean <= 0:
        return 0
    whole = math.floor(mean)
    fraction = mean - whole
    minimum_variance = fraction * (1 - fraction)
    variance = max(minimum_variance, variance)
    if abs(variance - mean) < 1e-10 * mean:
        return rng.poisson(mean)
    if variance > mean:
        fano = variance / mean
        jump = math.floor(fano)
        probability = jump * (fano - jump) / (2 * jump + 1 - fano)
        bursts = rng.poisson(mean / (jump + probability))
        return jump * bursts + rng.binomial(bursts, probability)
    if variance <= minimum_variance + 1e-12:
        return whole + int(rng.random() < fraction)
    size = mean * mean / (mean - variance)
    lower = math.floor(size)
    smallest = math.ceil(mean)
    if lower < smallest:
        upper_variance = mean * (1 - mean / smallest)
        probability = (variance - minimum_variance) / (
            upper_variance - minimum_variance
        )
        if rng.random() < probability:
            return rng.binomial(smallest, mean / smallest)
        return whole + int(rng.random() < fraction)
    upper = lower + 1
    lower_variance = mean * (1 - mean / lower)
    upper_variance = mean * (1 - mean / upper)
    probability = (variance - lower_variance) / (upper_variance - lower_variance)
    trials = upper if rng.random() < probability else lower
    return rng.binomial(trials, mean / trials)


@njit(cache=True)
def aggregate_response(
    events, mass, parent, means, factors, cap_ids, lower, resolution, rng
):
    """Moment approximation to a sum of independent per-event SBM responses.

    Gaussian motivation: multivariate CLT for N iid finite-variance clouds,
    giving mean N*mu and covariance N*Sigma (also the Gaussian limit in TAU).
    This is asymptotic, not a finite-N error bound. Event counts, budgets and bin
    response parameters are held fixed for the pair's batch as in the default.
    Linear interpolation of mean/covariance approximates their mass dependence;
    only expected mass is preserved exactly between calibrated nodes.
    """
    position = math.log2(mass) * resolution - lower
    node = int(math.floor(position))
    lower_mass = 2.0 ** ((node + lower) / resolution)
    upper_mass = 2.0 ** ((node + lower + 1) / resolution)
    # Linear interpolation in MASS (not log mass) preserves the exact expected
    # mass invariant of the two calibrated endpoints.
    weight = (mass - lower_mass) / (upper_mass - lower_mass)
    cap = cap_ids[parent]
    mean = means[cap, node] * (1 - weight) + means[cap, node + 1] * weight
    low_factor = factors[cap, node]
    high_factor = factors[cap, node + 1]
    # Interpolate covariance, not its non-unique eigenfactor: eigenvector signs
    # and degenerate eigenspaces may differ at adjacent calibration nodes.
    noise = math.sqrt(1 - weight) * (low_factor @ rng.standard_normal(len(mean)))
    noise += math.sqrt(weight) * (high_factor @ rng.standard_normal(len(mean)))
    out = events * mean + math.sqrt(events) * noise
    result = np.empty(len(mean), np.int64)
    for k in range(len(mean)):
        expectation = events * mean[k]
        variance = events * (
            (1 - weight) * (low_factor[k] @ low_factor[k])
            + weight * (high_factor[k] @ high_factor[k])
        )
        if expectation < 64 or variance < 1 or expectation < 8 * math.sqrt(variance):
            # Project cutoffs: avoid clipping a wide Gaussian at zero (mean bias).
            # Independent moment-matched marginal draws sacrifice correlations
            # with other cells, even if both marginal moments are preserved.
            result[k] = nonnegative_count(rng, expectation, variance)
        else:
            # At >=8 sigma from zero, negative Gaussian draws are extremely
            # unlikely, not mathematically impossible. Stochastic rounding
            # adds at most 1/4 count**2 marginal variance to the Gaussian law.
            value = out[k]
            result[k] = math.floor(value) + int(
                rng.random() < value - math.floor(value)
            )
    return result


@njit(cache=True, nogil=True)
def common_fragmentation(
    pairs,
    numbers,
    start,
    debris,
    debris_mass,
    derelicts,
    derelict_mass,
    new_debris,
    reference_masses,
    speeds,
    lengths,
    weights,
    tops,
    probabilities,
    cumulative,
    order,
    threshold,
    exponent,
    fixed,
    conserve,
    clip,
    counters,
    types,
    per_shell,
    per_length,
    rng,
    cdfs,
    length_ids,
    area_ids,
    response_means,
    response_factors,
    response_caps,
    response_lower,
    response_resolution,
    bulk_minimum,
    bulk_mass_limit,
    streams=None,
    events_by_shell=None,
):
    """Process common debris/cratering channels, stopping at satellite removal.

    The Python reference still selects satellite ages without replacement for
    active hits or catastrophic satellite breakups. Channel ordering is retained.
    Tracked mean mass per cell/pool is a closure, not individual mass tracking.
    Small batch moments are optional; every active hit reaches the inherited
    default disabling law. The float64 diagnostic counters lose unit precision
    above 2**53 even though population arrays remain int64.
    """
    nl, nq = reference_masses.shape
    for k in range(start, len(numbers)):
        shell, i, j = pairs[k]
        event_rng = rng if streams is None else streams[shell]
        if i == 0 or j == 0 or (i == 1 and j == 1):
            return k
        a = (
            derelicts[shell].sum()
            if i == 1
            else debris[shell, (i - 2) // nq, (i - 2) % nq]
        )
        b = (
            derelicts[shell].sum()
            if j == 1
            else debris[shell, (j - 2) // nq, (j - 2) % nq]
        )
        if a <= 0 or b <= 0 or (i == j and a < 2):
            counters[0] += numbers[k]
            counters[3] += numbers[k]
            continue
        ma = (
            derelict_mass[shell].sum() / a
            if i == 1
            else debris_mass[shell, (i - 2) // nq, (i - 2) % nq] / a
        )
        mb = (
            derelict_mass[shell].sum() / b
            if j == 1
            else debris_mass[shell, (j - 2) // nq, (j - 2) % nq] / b
        )
        target, projectile = (i, j) if ma >= mb else (j, i)
        mt, mp = (ma, mb) if ma >= mb else (mb, ma)
        catastrophic = 0.5 * mp * speeds[shell] ** 2 / mt >= threshold
        # SBM/Krisko: catastrophic reference mt+mp; cratering mp*v[km/s]**2.
        # These are physical laws inherited from the default, not speed tuning.
        # Removing a derelict needs the default's age-aware satellite handler,
        # including when a heavier debris object makes it the projectile.
        if projectile == 1 or (target == 1 and catastrophic):
            return k
        possible = (
            (a // 2 if catastrophic else a - 1)
            if i == j
            else (min(a, b) if catastrophic else (b if target == i else a))
        )
        events = min(numbers[k], possible)
        counters[0] += numbers[k]
        counters[3] += numbers[k] - events
        if events <= 0:
            continue
        kind = 0 if catastrophic else 1
        first_type = 1 if i == 1 or j == 1 else 2
        types[first_type, 2, kind] += events
        counters[1 if catastrophic else 2] += events
        if events_by_shell is not None:
            events_by_shell[shell, kind] += events
        pl, pq = (projectile - 2) // nq, (projectile - 2) % nq
        removed_mp = debris_mass[shell, pl, pq] * (events / debris[shell, pl, pq])
        debris[shell, pl, pq] -= events
        debris_mass[shell, pl, pq] -= removed_mp
        mp = removed_mp / events
        counters[4] += events
        if catastrophic:
            tl, tq = (target - 2) // nq, (target - 2) % nq
            removed_mt = debris_mass[shell, tl, tq] * (events / debris[shell, tl, tq])
            debris[shell, tl, tq] -= events
            debris_mass[shell, tl, tq] -= removed_mt
            mt = removed_mt / events
            ref = budget = mt + mp
            counters[4] += events
            counters[9] += events * (mt + mp)
        else:
            ref = mp * (speeds[shell] / 1000.0) ** 2
            budget = min(ref, mt + mp)
            counters[9] += events * mp
        parent = i if lengths[i] >= lengths[j] else j
        expected = weights[parent] * ref**exponent
        if (
            response_means.size
            and events >= bulk_minimum
            and ref <= bulk_mass_limit
            and ref > 2.0 ** (response_lower / response_resolution)
            and abs(budget - ref) < 1e-12 * ref
        ):
            aggregate = aggregate_response(
                events,
                ref,
                parent,
                response_means,
                response_factors,
                response_caps,
                response_lower,
                response_resolution,
                event_rng,
            )
            fragments = aggregate[:-2].reshape(reference_masses.shape)
            biggest, removed, added = 0, aggregate[-2], aggregate[-1]
            counters[12] += events
        else:
            fragments, biggest, removed, added = breakups(
                expected,
                probabilities,
                cumulative,
                reference_masses,
                order,
                events,
                budget,
                tops[parent],
                fixed,
                conserve,
                clip,
                event_rng,
                cdfs,
                length_ids[parent],
                area_ids,
            )
        fragment_mass = 0.0
        count = 0
        for length_bin in range(nl):
            for q in range(nq):
                number = fragments[length_bin, q]
                new_debris[shell, length_bin, q] += number
                per_length[length_bin] += number
                count += number
                fragment_mass += number * reference_masses[length_bin, q]
        if not catastrophic and conserve:
            crater = fragment_mass / events - mp
            debit = events * crater
            if target == 1:
                total_mass = derelict_mass[shell].sum()
                if debit != 0:
                    for age in range(derelict_mass.shape[1]):
                        derelict_mass[shell, age] -= (
                            debit * derelict_mass[shell, age] / total_mass
                        )
                counters[11] += debit
            else:
                debris_mass[shell, (target - 2) // nq, (target - 2) % nq] -= debit
            counters[9] += debit
        counters[5] += count
        per_shell[shell] += count
        counters[6] += removed
        counters[7] += added
        counters[8] = max(counters[8], biggest)
        counters[10] += fragment_mass
    return len(numbers)
