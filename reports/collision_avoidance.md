# Collision avoidance in collision_opt

The implementation follows the continuous size law in Daniel Jang and Richard
Linares, *Simulating the Evolution of Lethal Non-Trackable Population and its
Effect on LEO Sustainability*, [2024 manuscript, Equation 2 and Section 4.2](https://arxiv.org/html/2408.15025v1).
The work was subsequently published as *Simulating the Evolution of Lethal
Nontrackable Population for Low-Earth-Orbit Sustainability*,
[Journal of Spacecraft and Rockets (2026)](https://doi.org/10.2514/1.A36198).
The equation and parameter values here are taken from the accessible manuscript.

These are research model assumptions, not empirically measured probabilities
that an operator prevents a collision. All objects classified as active are
assumed controlled and maneuverable, with well-known orbits. Active–active
avoidance is set to 100%, matching the manuscript's scenario. Against an inactive
secondary of radius r metres, the avoidance probability is

    P_avoid(r) = 0.99 / (1 + exp(-25 * (r - 0.3)))
    collision_rate = unmitigated_collision_rate * (1 - P_avoid)

Derelicts and debris use this same size law; the source does not prescribe
separate tracking curves for these classes. With the configured derelict radius
of 1 m, active–derelict avoidance is approximately 99%. Derelict–derelict,
derelict–debris, and debris–debris rates receive no avoidance reduction.

| Secondary equivalent diameter | Active–inactive avoidance | Collision rate multiplier |
| --- | ---: | ---: |
| 1 mm | 0.0554% | 0.999446 |
| 1 cm | 0.0620% | 0.999380 |
| 10 cm | 0.1907% | 0.998093 |
| 30 cm | 2.2748% | 0.977252 |
| 60 cm | 49.5000% | 0.505000 |
| 1 m | 98.3374% | 0.016626 |
| 2 m | 99.0000% | 0.010000 |

The source uses **radius**, not diameter: its transition midpoint is 0.3 m radius
(0.6 m diameter). This is a conservative smooth tracking approximation; it does
not model the commonly quoted 10 cm catalogue limit as a sharp transition to
effective avoidance. Small debris consequently remains almost unmitigated.

Both `tools.test_tools.collision_opt` and `tools.test_tools.collision_opt_2` apply
this avoidance law. Each channel coefficient receives the multiplier before
caching and stochastic sampling.
Both maximum avoidance probabilities are configurable in `collision_config_opt.py`;
setting both to zero recovers the original collision rates. Create a fresh
module instance when changing config, since channel coefficients are cached.
The accelerated implementation now applies the same inherited multiplier when
building its cached bin-level coefficients, before grouping, SSA or tau leaps.
The older unselected `tools.collision` implementation retains its existing physics.

Run `.venv/bin/python scripts/plot_collision_avoidance.py` to regenerate
`results/environment_inputs/collision_avoidance.png` and the companion CSV.
The plot uses linear interpolation in log diameter between 201 samples of the
implemented law. The simulation evaluates the analytic equation at each bin's
existing equivalent collision radius. Broad size bins still use their existing
representative radii rather than integrating avoidance over each bin.

Run `.venv/bin/python -m pytest -q tests/test_collision_avoidance.py` to check the
published size transition, active–active suppression, unchanged inactive-only
channels, disabled avoidance, reversed entity order, and cached coefficients.

Validation: all six targeted tests (four avoidance cases plus two environment
initialization checks) passed, as did Ruff. A smoke run using collision_opt
completed 12 monthly physics cycles with four collisions, no active–active
events, and nonnegative populations. The accelerated draw-equivalence test
initially identified its missing avoidance multiplier. That gap is now corrected;
current default/accelerated coefficient and feature regressions are in
`tests/test_acceleration_model_sync.py`. See
[the acceleration assumptions audit](acceleration_assumptions.md) for numerical
limitations separate from this avoidance law.

## Standalone size grouping

`collision_config_opt.py` now selects `collision_opt_2.py`. It uses NumPy and the
normal simulation state, with no imports from either other collision implementation
or acceleration. Debris area-to-mass cells of the same length share one collision
coefficient, so a fully populated default shell needs 28 rates instead of 253.
After choosing a size pair, the sampler selects the individual area-to-mass bins
proportional to their remaining counts, without replacement. The existing
collision dictionary retains those bins for fragmentation. The original
`collision_opt.py` remains available. Seeded trajectories differ, while the
collision probability law is preserved.

Five warmed timing trials of the standalone Python shell samplers, using a
synthetic fully populated default-grid shell, gave 0.310 ms versus 0.256 ms at
20 initially expected events (1.21x), and 13.495 ms versus 12.110 ms at 1,000
initially expected events (1.11x). These are isolated sampler timings, not
whole-simulation speedups or the earlier compiled-sampler benchmark. Measurements
are saved in `results/environment_inputs/collision_opt_2_benchmark.json`.

The new tests compare grouped rates with sums of original bin-level rates,
check the without-replacement distribution and participant limits, and verify
that populations remain unchanged until fragmentation. A separate integration
smoke run with `fragmentation_opt_3` completed 12 monthly cycles and seven
collisions with nonnegative populations and masses.
