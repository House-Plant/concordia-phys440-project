"""Exact binomial CDF tables for the frequently repeated small fragment draws.

Inverse CDF sampling preserves the binomial law up to float64 CDF/tail rounding.
Larger n use NumPy's regular binomial sampler. Tables depend on grid probabilities,
never evolving masses. CDF basis/implementation:
https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.binom.html .
Multinomial factorization uses p_i/(sum of remaining p), an exact conditional
probability identity. The cutoff 256 is a memory/speed choice, not a physics
approximation; probabilities below CDF/uniform floating precision can disappear.
"""

from functools import lru_cache

import numpy as np
from scipy.stats import binom


@lru_cache(maxsize=4)
def tables(probabilities, maximum=256):
    p = np.asarray(probabilities)
    n = np.arange(maximum + 1)[None, :, None]
    k = np.arange(maximum + 1)[None, None, :]
    return np.ascontiguousarray(binom.cdf(k, n, p[:, None, None]))


def prepare(weights, area_probabilities):
    probabilities = []

    def indices(rows):
        result = []
        for row in rows:
            left = float(row.sum())
            ids = []
            for p in row[:-1]:
                conditional = min(1.0, max(0.0, p / left)) if left > 0 else 0.0
                if conditional not in probabilities:
                    probabilities.append(conditional)
                ids.append(probabilities.index(conditional))
                left -= p
            result.append(ids)
        return np.asarray(result, dtype=np.int64)

    length_indices = indices(weights)
    area_indices = indices(area_probabilities)
    return tables(tuple(probabilities)), length_indices, area_indices
