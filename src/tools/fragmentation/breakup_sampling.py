"""Drop-in acceleration for the original fragmentation cloud sampler only.

The parent module still owns classification, removals, cratering, disabling,
mass bookkeeping and diagnostics. These helpers generate fragment histograms.
"""

import numpy as np

from tools.core.compiled_kernels import breakups
from tools.fragmentation.binomial_tables import prepare


def sample_fast_breakups(
    model,
    state,
    reference_mass,
    mass_budget,
    events,
    power_law_cap,
    large_fragment_cap,
    rng,
    summary,
):
    # Factor the unchanged power law: N(M,L) = M**exponent * N(1,L).
    if not hasattr(model, "_cap_cache"):
        model._cap_cache = {}
    key = (power_law_cap, large_fragment_cap)
    if key not in model._cap_cache:
        weights = model.expected_fragments_per_length_bin(
            state.length_edges_m, 1.0, power_law_cap
        )
        top = len(state.length_edges_m) - 2
        if large_fragment_cap is not None:
            while top > 0 and state.length_edges_m[top] >= large_fragment_cap:
                top -= 1
        model._cap_cache[key] = (weights, top, bool(weights.sum() > 0))
    weights, top, _ = model._cap_cache[key]
    # Only individual events need an expected fragment-count vector.
    expected = weights * reference_mass**model.mass_exponent
    if not hasattr(model, "_sample_tables"):
        model._sample_tables = {}
        model._order = np.column_stack(
            (model.heaviest_length_bin, model.heaviest_area_to_mass_bin)
        )
        model._empty_tables = (
            np.empty((0, 0, 0)),
            np.zeros((1, len(weights) - 1), dtype=np.int64),
            np.zeros((len(weights), state.debris_mass_kg.shape[1] - 1), dtype=np.int64),
        )
    if getattr(model.config, "cdf_tables", False):
        if power_law_cap not in model._sample_tables:
            model._sample_tables[power_law_cap] = prepare(
                weights[None], model.area_to_mass_probabilities
            )
        cdfs, length_ids, area_ids = model._sample_tables[power_law_cap]
    else:
        # The kernel falls back to ordinary conditional binomial draws.
        cdfs, length_ids, area_ids = model._empty_tables
    order = model._order
    clouds, largest, removed, added = breakups(
        expected,
        model.area_to_mass_probabilities,
        model.area_to_mass_cumulative,
        state.debris_mass_kg,
        order,
        events,
        mass_budget,
        top,
        model.fragment_count_sampling == "fixed",
        model.enforce_mass_conservation,
        model.clip_area_to_mass_to_edges,
        rng,
        cdfs,
        length_ids[0],
        area_ids,
    )
    summary["largest_breakup_fragments"] = max(
        summary["largest_breakup_fragments"], largest
    )
    summary["fragments_removed_for_mass"] += removed
    summary["large_fragments_added"] += added
    return clouds
