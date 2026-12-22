"""Drop-in acceleration for the original fragmentation cloud sampler only.

The parent module still owns classification, removals, cratering, disabling,
mass bookkeeping and diagnostics. These helpers generate fragment histograms.
"""

import numpy as np

from tools.fragmentation.binomial_tables import prepare
from tools.core.compiled_kernels import aggregate_response, breakups
from tools.fragmentation.responses import prepare_responses


def _response_grid(model, state):
    """Reuse the exact production response grid and calibration/cache key."""
    nq = state.debris_counts.shape[2]
    model._lengths = np.array([
        model.entity_length(state, ("active", 0, 0, 0)),
        model.entity_length(state, ("derelict", 0, 0, 0)),
        *np.repeat(state.length_edges_m[1:], nq),
    ])
    weights, tops = [], []
    for length in model._lengths:
        cap = min(length, model.power_law_max_length) if model.cap_length_at_parent_size else model.power_law_max_length
        weights.append(model.expected_fragments_per_length_bin(state.length_edges_m, 1.0, cap))
        top = len(state.length_edges_m) - 2
        if model.cap_length_at_parent_size:
            while top > 0 and state.length_edges_m[top] >= length:
                top -= 1
        tops.append(top)
    model._parent_index = {float(length): i for i, length in enumerate(model._lengths)}
    model._pair_weights = np.asarray(weights)
    model._tops = np.asarray(tops, dtype=np.int64)
    model._responses = prepare_responses(
        model, state,
        int(getattr(model.config, "response_resolution", 64)),
        int(getattr(model.config, "response_samples", 32768)),
        int(getattr(model.config, "response_seed", 731)),
        float(getattr(model.config, "bulk_mass_limit_kg", 10.0)),
    )


def sample_fast_breakups(model, state, reference_mass, mass_budget, events,
                         power_law_cap, large_fragment_cap, rng, summary,
                         allow_bulk, mode):
    if mode not in ("compiled", "bulk"):
        raise ValueError(f"Unknown breakup sampling mode: {mode}")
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
    weights, top, has_fragments = model._cap_cache[key]
    # Same eligibility as the production kernel, with an exclusive upper
    # bound to avoid indexing beyond the final interpolation node.
    if (mode == "bulk" and allow_bulk and model.enforce_mass_conservation
        and model.clip_area_to_mass_to_edges and events >= getattr(model.config, "bulk_minimum", 128)
        and 2**-22 < reference_mass < getattr(model.config, "bulk_mass_limit_kg", 10.0)
        and abs(mass_budget - reference_mass) < 1e-12 * reference_mass
        and has_fragments):
        if not hasattr(model, "_responses"):
            _response_grid(model, state)
        parent = 0 if large_fragment_cap is None else model._parent_index[float(large_fragment_cap)]
        means, factors, caps, lower, resolution = model._responses
        aggregate = aggregate_response(events, reference_mass, parent,
                                       means, factors, caps, lower, resolution, rng)
        summary["bulk_breakups"] += events
        summary["fragments_removed_for_mass"] += int(aggregate[-2])
        summary["large_fragments_added"] += int(aggregate[-1])
        # Largest individual breakup is undefined for aggregated clouds.
        return aggregate[:-2].reshape(state.debris_mass_kg.shape)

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
        expected, model.area_to_mass_probabilities, model.area_to_mass_cumulative,
        state.debris_mass_kg, order, events, mass_budget, top,
        model.fragment_count_sampling == "fixed", model.enforce_mass_conservation,
        model.clip_area_to_mass_to_edges, rng, cdfs, length_ids[0], area_ids,
    )
    summary["largest_breakup_fragments"] = max(summary["largest_breakup_fragments"], largest)
    summary["fragments_removed_for_mass"] += removed
    summary["large_fragments_added"] += added
    return clouds
