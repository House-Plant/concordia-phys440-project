"""Exact event sampling and SBM mass correction without Python event loops.

No fastmath: mass accounting and probability comparisons require ordinary IEEE
arithmetic. Generators are the state's persistent NumPy component streams.
"""

import math

import numpy as np
from numba import njit


@njit(cache=True)
def collision_events(channels, coefficients, counts, dt, rng):
    remaining = counts.copy()
    tally = np.zeros(len(channels), np.int64)
    order = np.empty(len(channels), np.int64)
    used = 0
    rates = np.empty(len(channels))
    elapsed = 0.0
    while elapsed < dt:
        total = 0.0
        for k in range(len(channels)):
            i, j = channels[k]
            a, b = float(remaining[i]), float(remaining[j])
            pairs = a * (a - 1) / 2 if i == j else a * b
            rates[k] = pairs * coefficients[k]
            total += rates[k]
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
        tally[selected] += 1
        i, j = channels[selected]
        remaining[i] -= 1
        remaining[j] -= 1
    return tally, order[:used]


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
    """Exact multinomial factorization into conditional binomial draws."""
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
def balance_cloud(cloud, masses, mass_budget, order, cumulative, top_bin, rng):
    """Same heaviest-first removal and stochastic residual deposition as opt_3."""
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
):
    """Process common debris/cratering channels, stopping at satellite removal.

    The Python reference still selects satellite ages without replacement for
    active hits or catastrophic satellite breakups. Channel ordering is retained.
    """
    nl, nq = reference_masses.shape
    for k in range(start, len(numbers)):
        shell, i, j = pairs[k]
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
        if target == 1 and catastrophic:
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
            rng,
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
