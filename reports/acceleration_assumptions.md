# Accelerated models: default alignment and approximation audit

This audit follows the modules selected by `tools.core.config.default_config`,
not the older, unselected `tools.collision` / `tools.fragmentation` implementations.
The current default uses `collision_opt_2`, `fragmentation_opt_3`, the ESA
interpreter, and the shared source/sink and recorder. Physical inputs are now
inherited by `opt_config.py`; `exact_config.py` also inherits the default's
timestep/controller settings. Only the fast configuration changes numerical
integration controls. Existing output/checkpoints record their original scenario.
Pickles do not version Python class implementations: changed source fields or
cached collision coefficients require explicit migration, so start a fresh
experiment to use these defaults rather than mixing an old state with new code.

## Modelling changes carried into acceleration

| Change in the default | Accelerated implementation and retained assumptions |
| --- | --- |
| MOCAT size-dependent avoidance | Cached bin-level coefficients now multiply the geometric rate by `1-P_avoid` using the shared default method, before either grouping, SSA or tau leaping. Active–active avoidance is 1; active–inactive maximum avoidance is 0.99. The inactive **radius** is used, including derelicts. All active objects are treated as controlled/maneuverable. These are scenario assumptions, not measured operator performance. Basis: [MOCAT manuscript, Eq. 2 and Sec. 2.2](https://arxiv.org/html/2408.15025v1#S2.SS2). |
| Size-dependent mission loss | Active impacts reach the inherited default handler. Anchors are 0.01% at 1 mm, 10% at 1 cm, and 100% at 10 cm, with the default's log-log interpolation and endpoint clamping. A geometric bin-centre projectile length represents the whole bin. Applying a **bus-impact** lethality law over the entire collision area approximates appendage/bus exposure. Basis: [NASA OTPS (2024), Appendix A, printed pp. 63–64, Fig. A-1](https://ntrs.nasa.gov/citations/20240003484). |
| Fixed service lifetime and PMD | Both modes use the same `SourceSinkModule`: 15-year planned lifetime, age-bin maturity instead of an exponential hazard, and 90% PMD success. Failures become derelicts at the same age and are not given repeated disposal attempts. Successful PMD removes the host immediately, omitting maneuver/transit time. The lifetime is a project scenario choice; 90% is a mitigation benchmark, not observed global compliance. References carried from the default: [ESA (2026), Sec. 7.2](https://www.sdo.esoc.esa.int/publications/Space_Environment_Report_I10R1_20260908.pdf), and the direct-removal abstraction in [MOCAT, Sec. 3](https://arxiv.org/html/2408.15025v1#S3). |
| Shared launch projections | Same shared projection and Poisson source; the live default and accepted run use **constant** launches. Linear/logistic sensitivities remain available. Complete SATCAT years 2023–2025 determine the initial rate, slope and fixed shell weights; expected launches are integrated over each step. Last/current catalogue mean altitude approximates injection altitude. Long-term continuation is a project scenario/data fit, not a traffic forecast; see [environment input provenance](environment_inputs.md). |
| ESA small-debris background | Fast and default initialization now agree, including the optional joint-population replacement path. The background comes from [ESA report Fig. 2.9](https://www.sdo.esoc.esa.int/publications/Space_Environment_Report_I10R1_20260908.pdf); local 1–10 cm densities are scaled by the [MASTER-8 global millimetre/centimetre count ratio](https://sdup.esoc.esa.int/discosweb/statistics/). Shared size/altitude profiles, fresh-SBM conditional A/M distributions for a surviving population, figure extraction and mixed catalogue/profile epochs remain approximations. Full assumptions, units and attribution: [ESA input README](../data/raw/esa/README.md). |
| Interval recording | The accelerated recorder directly reuses the default implementation and interval setting, with a separate output filename. Every collision is accumulated; populations are endpoint snapshots. `dt_s` is the recorded interval, and `finish` flushes the last partial interval. Within-interval population transients and individual event times are not retained. This is a project observation policy with no additional physics/RNG draws. |

The NASA breakup coefficients, catastrophic threshold, A/M law, parent caps and
tracked crater-mass bookkeeping remain those of the current default. Physical
basis: [Johnson et al. (2001)](https://doi.org/10.1016/S0273-1177(01)00423-9) and
[Krisko (2011), printed pp. 4–5](https://orbitaldebris.jsc.nasa.gov/quarterly-news/pdfs/odqnv15i4.pdf).
The reference mass is `mt+mp` for catastrophe and `mp*v[km/s]^2` for cratering;
the 40 J/g threshold is stored as 40,000 J/kg. The calibrated bulk response is
an additional numerical approximation, not part of those empirical laws.

## Where numerical precision is lost

These limitations are also noted next to their implementation. A citation below
supports the method's basis; it does **not** establish an error guarantee for this
project's thresholds, orbital application or long-term forecasts.

| Location / method | Basis, retained quantities and limitations |
| --- | --- |
| `collision_events`: individual SSA | Exponential waiting times and propensity-weighted channel selection follow [Gillespie (1977)](https://doi.org/10.1021/j100540a008). Adjacent-rate updates preserve the pair-count algebra. This is conditional on fixed geometry/speed and the in-step reservation policy. Source, fragmentation feedback and drag occur in separate controller stages; “exact” sampling does not remove that splitting error or the homogeneous-shell assumption. |
| `grouped_collisions`: size grouping | Exact pair-count identity: summing same-size A/M pairs gives `N*(N-1)/2`; choose participants proportional to remaining counts, without replacement. Requires identical radius **and avoidance coefficient** within each length group. Future A/M-dependent geometry or tracking would invalidate grouping. No extra distribution fit, but RNG draw order changes. |
| `leaped_collisions`: Poisson batches | Frozen-rate Poisson increments use the basis of [Gillespie (2001)](https://doi.org/10.1063/1.1378322). The mean-exposure guard is inspired by leap-condition/critical-channel ideas in [Cao et al. (2006)](https://doi.org/10.1063/1.2159468), and is **not** their complete drift/variance adaptive algorithm. Expected inventory/crater exposure is bounded by 0.005; realized fluctuations and global error are not. The minimum 32 expected events is a project heuristic. Bulk/SSA splitting loses continuous competition and mass feedback. Bulk first arrivals use a frozen-rate order statistic; individual SSA arrivals retain their actual order. An infeasible leap falls back to SSA; rejection is not a proven unbiased post-leap bridge. |
| Surviving-target reuse | Fast mode permits repeated noncatastrophic hits on inactive survivors. The default reserves both participants for the whole collision stage. Classification uses tracked pooled mean masses held fixed during that stage; subsequent crater erosion can change classification. Active objects keep the default reservation policy. This is a project numerical policy motivated by retaining cratered targets, not a separately calibrated physical model. Individual-event reference mode preserves the default reservation policy. |
| Outer timestep / operator splitting | Fast `dt_max=62500 s` and `n=10^12` replace the small absolute collision-count cap. The timestep and inactive count cap are project choices, with no literature-prescribed tolerance. Sources, collision selection, fragmentation and atmosphere run sequentially; rates and budgets do not update continuously across all stages. Earlier timestep checks used the previous physical scenario and do not validate today's inputs. Refine timestep separately from leap tolerance and moment calibration. |
| `table_multinomial`, `binomial_tables` | Exact conditional identity `p_i/sum(remaining p)`, implemented using the [SciPy binomial CDF](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.binom.html) for `n<=256` and ordinary binomial sampling above it. The cutoff changes memory/speed, not the intended law. Float64 CDF/cumulative subtraction and finite uniform precision can lose vanishing tails. |
| `breakups`, `balance_cloud` | Original discrete SBM sampling and Krisko-motivated heaviest-first correction, with stochastic residual deposition. Stochastic rounding closes mass in expectation, not in each cloud. Whole-object removal at representative masses is a grid approximation; a floating comparison at a boundary can change one object. |
| `residual_moments` | Law of total expectation/variance analytically integrates the default residual categorical choice and rounding. This avoids missing rare residual choices in finite MC; it adds no distribution fit to that conditional calculation. Other pre-correction outcomes still require finite sampling. |
| `response_moments` / calibration | Deterministic-mixture balance weights are based on [Veach & Guibas (1995)](https://doi.org/10.1145/218380.218498). The project's **self-normalization** introduces finite-sample bias. SEM measures calibration noise, not grid bias or total simulation error. Proposal thresholds are variance-reduction heuristics, not physical cutoffs. A reused response cache fixes calibration error across simulation seeds; vary `response_seed` and sample count too. |
| `responses.py`: grid/covariance | Log-spaced mass nodes, with linear-in-mass interpolation of means and covariances. Expected mass is preserved between endpoints; other nonlinear mass dependence is approximated. Project controls: 64 nodes per doubling, 32,768 samples per node, lower reference mass `2^-22 kg`, upper bulk reference mass 10 kg. Clipping negative covariance eigenvalues to zero enforces PSD and changes the estimated covariance. These controls need convergence checks; they are not NASA parameters. |
| `aggregate_response`: Gaussian closure | Conditional iid sums have mean `N*mu` and covariance `N*Sigma`; a multivariate CLT motivates Gaussian sampling, also consistent with the Gaussian limit discussed in Gillespie (2001). At least 128 events is a project eligibility rule, not a finite-sample CLT guarantee. Skewness/extreme tails are lost; stochastic integer rounding adds up to 0.25 marginal count variance. The 64-count, unit-variance and eight-standard-deviation thresholds are project heuristics. Eight sigma makes a negative Gaussian exceptionally unlikely, not mathematically impossible. |
| `nonnegative_count`: rare marginals | Project moment closure derived from `E[sum_{1..Poisson(lambda)} J]=lambda*E[J]` and `Var=lambda*E[J^2]`, or equal-mean binomial mixtures for underdispersion. Adjacent integer burst sizes reproduce mean/feasible variance, **not** the original tail law or higher moments. Drawing rare marginals independently loses cross-cell correlations. Integer mean fraction `f` requires variance at least `f*(1-f)`; smaller requested variance is raised to that floor. These are explicit mathematical choices, not a model endorsed by the breakup references. |
| Parallel shells | Independent shell RNG streams follow [NumPy SeedSequence guidance](https://numpy.org/doc/stable/reference/random/parallel.html). No generator or writable shell cell is shared between workers; the [Numba Generator caveat](https://numba.readthedocs.io/en/stable/reference/numpysupported.html#generator-objects) motivates that ownership. Switching from global to shell streams changes seeded trajectories. Thread/batch scheduling with the same streams is regression-tested for equivalence. |
| Arithmetic and diagnostics | Numba uses float64 without `fastmath`; count arrays are int64. Float64 pair rates and diagnostic counters lose integer-unit precision above `2^53`; cumulative propensities lose sufficiently tiny channels. Int64 also has a finite range. Mass addition/subtraction has summation-order roundoff. The largest-single-breakup diagnostic excludes bulk clouds; it is not the maximum over all simulated events. |

## Shared physical limitations retained deliberately

Both backends use broad size/A/M cells, representative collision radii, fixed
relative speeds, uniform mixing within spherical shells and tracked **mean** mass
per pool rather than a mass distribution. Collision geometry uses the default's
representative size, lethality uses a geometric bin centre, and parent-size caps
use the upper edge. These choices represent different properties of the same
unresolved bin; they are not equivalent to integrating all kernels over size.
The parent-size/A/M closure is inherited from the default's discretization of
the Johnson/Krisko model, not justified by faster runtime.

The core default's 10 km/s relative speed and representative satellite properties
(500 kg, 1 m collision radius, 4 m² drag area, drag coefficient 2.2) are inherited
project inputs, not object-by-object SATCAT measurements. The default file does
not cite a calibration for them or for the atmospheric density normalization and
power exponent. No empirical citation is invented here: the breakup/drag papers
support their equations, not those particular input choices. Fixed-age retirement
also resolves ages only to the default one-year cells; within-cell lifetime and
launch/retirement timing are unresolved.

Fragments remain in their collision shell with no ejection orbit or delta-v.
The acceleration does not implement the full orbit-resolved NASA breakup model.
See the physical audit in [population growth diagnosis](population_growth_diagnosis.md).

Atmospheric decay follows the circular-orbit expression in
[D'Ambrosio, Lifson & Linares (2022), Eq. 14](https://arxiv.org/html/2206.05345v1).
Both modules use `p=1-exp(-|dh/dt|*dt/width)` and at most one shell crossing per
step. The mean discrete speed is `width*p/dt`, below the prescribed speed for
large timesteps. Fixed midpoint densities, no solar variation, reference A/M
after crater erosion, and drag on active spacecraft without station-keeping are
retained limitations. The cited decay equation does not validate these extra
approximations. Vectorized transfers reproduce the default rather than correct
its transport model.

## Validation scope

`tests/test_acceleration_model_sync.py` checks current default/accelerated physical
configuration and initialization, source/age/mass transfers, cached collision
rates with avoidance on/off in all three execution modes, NASA lethality anchors,
active-hit disabling and crater bookkeeping, and identical recorder output.
Existing differential tests retain seeded ungrouped collision equality, grouped
selection probabilities, individual cloud statistics and bulk moment tests.

The historical timing/ensemble results in [acceleration.md](acceleration.md) used
older SATCAT/constant-launch assumptions. They cannot establish speed or physical
accuracy for the new ESA/avoidance/retirement/PMD scenario. New run measurements are
stored separately under `results/benchmarks/model_sync_20261202/`.

The fresh seed-42 accelerated run reached **year 200 in 79.104 seconds** on the
Apple M2, with 100,986 timesteps, per-step population/mass checks, monthly output
and ten-second checkpoints. Its saved source configuration confirms **constant**
launches, the ESA interpreter, 15-year retirement and 90% PMD success. Existing
Numba/response caches were available. There were 443,310 collisions and **zero
bulk collision/breakup batches** in this trajectory: it exercises the new
physical configuration and individual sampling, while separate moment tests
cover the bulk kernels. Its speed difference from the older run must not be
credited solely to code optimization, because the physical scenario changed.

All **137 tests passed**, including the 14 new alignment cases. CSV event totals
and final populations are checked against the reloaded checkpoint. Reproduce:

```sh
uv run --locked pytest -q
uv run --locked python scripts/benchmark_simulation.py --years 200 --seed 42 --check-every-step --checkpoint results/benchmarks/model_sync_repeat/year200.pkl --record results/benchmarks/model_sync_repeat/year200.csv
```

Machine-readable configuration, timing, output checks and implementation hashes
are in `results/benchmarks/model_sync_20261202/summary.json`. The reference
benchmark now selects the current default modules and its `n=100`/timestep
history settings rather than silently using the older `n=10` control.

For a research convergence study, vary timestep, leap tolerance, grid resolution,
response samples and calibration seed independently; compare ensembles with the
current default/compiled individual-event mode from the same physical state.
Check >=1 mm, >=1 cm and >=10 cm populations, active/derelict splits, mass and
creation/removal fluxes. Local agreement or a fast 200-year run is not validation
against a high-fidelity environment model or observations.
