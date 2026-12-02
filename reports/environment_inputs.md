# Launch and initial debris inputs

This change targets the normal default configuration. The acceleration files
and their work in progress were not edited. Runtime implementation is in
`tools.sourcesink.projections` and `tools.data_import`; the core initializer has
one optional hook for importing a complete debris population with masses.

## Launch model

[Wilson et al., *Modelling future launch traffic and the associated risk to new
missions*](https://doi.org/10.1016/j.asr.2025.07.055) motivates varying traffic
with time and estimating orbital distributions from historical launches.
The implementation here is a reduced payload-only scenario model, not a
reproduction of the paper's fitted multi-class model or its numerical forecasts.

The checked-in SATCAT snapshot supplies 2,403, 2,594, and 4,400 payload launches
in 2023, 2024, and 2025 respectively within the default 200–2,000 km grid.
The 2025 count is consistent in scale with [ESA's account of more than 4,000
payloads placed in orbit in 2025](https://www.esa.int/cs/media/payloads-and-objects-2026-space-environment-report).
These are satellites deployed, not rocket flights. No count of rocket flights
is substituted for a payload count.

Only Earth-centred payloads with launch dates in those complete years are used.
Decayed payloads are retained when estimating traffic. SATCAT stores current or
last orbits rather than deployment histories, so the altitude allocation is a
proxy for destination traffic: orbit raising, decay, deployments from a carrier,
missing orbits, and catalogue completeness can bias it. The file has no reliable
mission destination reconstruction. We do not fit to the incomplete 2026 year.

Let `t` be elapsed simulation years, `R0 = 4400/year`, and
`s = (4400 - 2403)/(2025 - 2023) = 998.5/year^2`.
The shell weights are the 2025 histogram divided by 4,400. Traffic stays at those
weights in every growth scenario. The available scenarios are:

| Config value | Total annual payload rate |
| --- | --- |
| `none` | zero, a control for internally generated growth |
| `constant` | `R0`, historical-repeat control and the default |
| `linear` | `R0 + s*t`, unbounded trend sensitivity |
| `moderate` | logistic saturation at `2*R0` |
| `high` | logistic saturation at `4*R0` |

For the logistic cases, `R(t) = K/[1 + (K/R0 - 1)*exp(-g*t)]`, with
`g = (s/R0)/(1-R0/K)`. This matches both the initial rate and initial slope.
The **2x and 4x caps are analyst choices for sensitivity testing**, not measured
capacities or published forecasts. Long-term predictions should be reported
across these choices, rather than treating one growth curve as established.

Each timestep samples independent Poisson launches per shell using the exact
integral of the chosen rate over that timestep. Expected launch budgets are
therefore independent of adaptive timestep partitioning. Zero-traffic shells
stay empty unless populated by other processes. The old constant scalar or
per-shell `launch_rates_per_year` setting still works in configurations that do
not define `launch_scenario`; its legacy scalar meaning remains **per shell**.

Select a case by changing `launch_scenario` in
`src/tools/sourcesink/config/default_config.py`. For experiments in Python:

```python
from types import SimpleNamespace
from tools.core.controller import controller
from tools.sourcesink.sourcesink import SourceSinkModule

simulation = controller()
settings = SimpleNamespace(**vars(simulation.sourcesink.config))
settings.launch_scenario = "moderate"
simulation.sourcesink = SourceSinkModule(settings)
simulation.state.sourcesinkModule = simulation.sourcesink
simulation.run(20 * 365.25 * 86400)
```

Use a separate recorder output per experiment; constructing the normal
controller replaces the default `results/simulation.csv`. The comparison script
below does not instantiate the controller or touch that output.

Retirement now uses a fixed 15-year planned lifetime, an explicit scenario
assumption. Only cells at or above that age retire, using their own tracked
masses; younger cells are untouched. This replaces the age-independent
exponential lifetime. Future rocket bodies and mission-related debris remain
absent from the launch source.

The default PMD success is **90% as a compliant benchmark**, not observed global
behaviour: [ESA 2026, Section 7.2](https://www.sdo.esoc.esa.int/publications/Space_Environment_Report_I10R1_20260908.pdf)
uses this IADC mitigation target/reference. [MOCAT Section 4.2](https://arxiv.org/html/2408.15025v1#S4.SS2)
instead distinguishes historical non-constellation payloads (40%) from
constellations (90%). Our pooled payload population cannot resolve those
classes, so the default must not be described as a measured fleet average.
Successful disposal remains a direct-reentry sink approximation: maneuver time,
fuel and the disposal orbit are not propagated.

Derelict retrieval or independent disposal after mission loss is excluded at the
user's request. Failed PMD and collision-disabled spacecraft remain derelicts
and are still subject to the existing atmospheric decay, with no later PMD retry.

## Initial debris

See [the input provenance and coverage limits](../data/raw/esa/README.md).
The default interpreter adds **51,667,887** estimated 1–10 mm objects and
**336,964** statistical 1–10 cm objects to **11,193** catalogue non-payload
objects. Active and derelict payload counts remain **16,541** and **1,697**.
The initial debris total is **52,016,044**;
the added background peaks in the **800–850 km** shell.

This is a data-backed improvement to a covered size range, not validation of
the complete initial environment. Millimetre altitudes are approximated; large
objects still need physical-property data; the size/A/M closure and coarse
decade-wide size bins affect drag, collision areas, and represented masses.
These limitations matter when interpreting a collision cascade.

## Impact disabling

The selected `fragmentation_opt_3` now uses [NASA OTPS 2024, Appendix A,
Figure A-1, printed pp. 63–64](https://ntrs.nasa.gov/citations/20240003484):
mission-ending probability conditional on a bus impact is assumed to be
0.01% at 1 mm, 10% at 1 cm and 100% at 10 cm. NASA explicitly notes limited
data for these assumptions. Our interpolation is linear in log size/log
probability, evaluated at the geometric representative size of the bin, and
clamped to the endpoint probabilities. Applying bus lethality to our entire
collision cross-section is another approximation, potentially overestimating
bus exposure. Catastrophic breakup still uses the existing specific-energy
criterion. The older fragmentation implementations retain their existing law.

To replace all debris with a prepared research-model joint population, set
`initial_debris_population_path` in the core config. Its CSV columns are:

```text
altitude_m,length_m,area_to_mass_m2_per_kg,count,mass_kg
525000,0.03,0.2,100,0.007
```

`count` can be a statistical weight; `mass_kg` is per object. The importer bins
the joint coordinates, retains the per-cell weighted mean mass, and applies
largest-remainder rounding to preserve the rounded total inside the grid.
Rows outside the grid are excluded. This schema is a prepared export format,
not a claim to parse native ORDEM binary files or native MASTER formats.
It replaces the legacy/statistical debris rather than adding a second copy.

## Tests and comparison

```sh
.venv/bin/python scripts/compare_environment_inputs.py
.venv/bin/pytest -q tests/test_launch_projections.py tests/test_debris_import.py tests/test_environment_initialization.py tests/test_controller.py tests/test_fragmentation.py tests/test_atmosphere.py tests/test_state_mass.py
```

The comparison saves CSV tables and a PNG to `results/environment_inputs/`.
It checks the launch driving force in isolation, using 2,000 Poisson population
realisations per case. The expected budgets are:

| Scenario | Payloads over 20 years | Payloads over 50 years |
| --- | ---: | ---: |
| none | 0 | 0 |
| constant | 88,000 | 220,000 |
| linear | 287,700 | 1,468,125 |
| moderate | 162,563 | 426,561 |
| high | 271,773 | 799,363 |

Validation: **49 relevant tests passed**. Checks include independent numerical
quadrature of launch integrals; timestep partition invariance; Poisson ensemble
means; inclusion of decayed payloads; invariance of total traffic to shell count;
the km^3 conversion and overlap volumes; differential density subtraction;
population/mass import; and initialization plus one normal physics cycle.
Ruff checks pass on the changed code. The figure has been visually inspected.

No 20/50-year collision cascade was run for this comparison. These totals do
not include retirement, disposal, atmospheric sinks, or collisions and cannot
establish the cause or timing of the year-20 slowdown. The old launch setting
injected 2,000 payloads/year uniformly across 36 shells; the new default raises
that to 4,400/year with empirical altitude concentrations. The additional debris
also raises the initial collision exposure. Neither change should be interpreted
as a performance fix or tuned to suppress population growth.

## Historical fifteen-second probes toward 200 years

These measurements predate millimetre initialization, age-based retirement,
size-dependent disabling and the new disposal settings; they are not benchmarks
of the current defaults.

Run with `.venv/bin/python scripts/probe_launch_scenarios.py --seconds 15 --years 200`.
These use the normal default physics, the new ESA background, seed 42, adaptive
timesteps, and the normal per-step CSV recorder. Only the scenario and output
destination change; the exit-time fragmentation printout is disabled. Each case
starts independently. Initialization is excluded from the 15-second budget.
The budget is checked between full physics steps.

| Scenario | Year reached in 15 s | Final debris objects | Final timestep (s) | Total wall time extrapolated to year 200 |
| --- | ---: | ---: | ---: | ---: |
| none | 95.64 | 9,337,623 | 1,000,000 | 33 s |
| constant | 31.74 | 41,935,193 | 389,465 | 1.9 min |
| moderate | 12.92 | 21,432,275 | 67,996 | 6.4 min |
| linear | 10.55 | 30,638,508 | 33,304 | 10.2 min |
| high | 9.11 | 34,122,036 | 48,364 | 13.1 min |

The extrapolation uses progress during approximately the final six wall-clock
seconds and assumes that speed persists. It is not a completed 200-year run.
No-launch throughput stayed fairly steady. Constant traffic slowed, and growth
cases slowed substantially: their early progress of 1.6–2.0 simulated years per
wall second fell to 0.25–0.51 in the final measurement window. Their estimates
are therefore optimistic continuations, not reliable completion-time forecasts.
The probes have not reached the later, saturated portions of the growth cases.

Assessment: the no-launch control looks comfortably feasible, and historical
repeat looks plausible. The short growth probes do not establish whether 200
years remains practical. The adaptive timestep has already contracted by
roughly 15–30 times relative to the no-launch case. Collision sampling accounts
for approximately half the measured runtime; the launch module accounts for
only about 3–5%. This points toward increasing collision exposure and the
resulting timesteps as the immediate computational issue.

Raw samples, module timing totals, generated configs, and separate simulation
CSVs are under `results/environment_inputs/probe_1796185498895207000/`.
The probe script creates a new output directory each time and does not replace
`results/simulation.csv` or edit any physics configuration.

## Five-minute historical-repeat follow-up

The same normal-physics case, seed 42, was run toward year 200 with a 300-second
wall-time budget. It stopped at **year 66.9877 after 300.0004 seconds**, without
an exception, rather than completing the 200-year target.

| Wall time | Simulated year |
| --- | ---: |
| 1 minute | 49.75 |
| 2 minutes | 56.98 |
| 3 minutes | 60.98 |
| 4 minutes | 64.30 |
| 5 minutes | 66.99 |

Final state: **382,086,733 debris objects**, 15,791 active satellites, 32,025
derelict satellites, 37,959 timesteps, and 669,288 sampled collisions. The final
timestep was **8,079 seconds (2.24 hours)**. The final measurement window advanced
at **0.04135 simulated years per wall second**, roughly **47 times slower** than
the initial three-second average. Collision sampling consumed 58% of runtime;
CSV recording consumed 12%.

The earlier short-probe estimate of roughly two minutes to year 200 was too
optimistic. Holding the final speed constant would require another **54 minutes**;
continued slowdown could require substantially longer. This run establishes
progress to year 67 and the slowdown, not eventual completion or failure at 200.

Reproduce:

```sh
.venv/bin/python scripts/probe_launch_scenarios.py --seconds 300 --years 200 --scenarios constant
```

Samples and complete recorded CSV output are in
`results/environment_inputs/probe_1796186311692247000/constant/`.
