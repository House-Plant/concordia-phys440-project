# Diagnosis of the historical-repeat debris growth

The strongest demonstrated driver is the collision scenario: operational
satellites receive the full geometric collision rate, including collisions
with other operational satellites. Millimetre-scale fragmentation then turns
each large breakup into millions of objects. Long residence times at high
altitude allow these fragments to accumulate. There is also a confirmed mass
conservation error in non-catastrophic satellite impacts.

The circular-orbit drag equation is correct. Its density input, shell transport
integration, treatment of operational satellites, and omission of fragment
ejection orbits need further work. These results do not validate the current
200-year forecast. Production physics and acceleration files were not edited
for this diagnosis; controls are isolated in diagnostic scripts.

## What the five-minute run actually contains

At simulated year 66.9877, the recorded debris population is:

| Size | Count |
| --- | ---: |
| 1–10 mm | 375,733,950 |
| 1–10 cm | 6,253,749 |
| 10 cm and larger | 99,034 |

Thus 98.34% of the count is millimetre debris. 86.52% is above 1,000 km;
47.67% is in the 1,100–1,150 km shell alone. The initializer supplied no
sub-centimetre background, so growth relative to the starting *total* mixes
environmental evolution with filling an initially missing size range.
Totals from studies that track only objects above 10 cm are not comparable
to this simulation's total above 1 mm.

![Diagnostic comparisons](../results/environment_inputs/population_diagnosis.png)

## The central fragmentation scaling is implemented correctly

[Krisko (2011), printed pp. 4–5](https://orbitaldebris.jsc.nasa.gov/quarterly-news/pdfs/odqnv15i4.pdf)
gives `N(>=L) = 0.1 M^0.75 L^-1.71`, with lengths in metres. The configured
40,000 J/kg catastrophic threshold is 40 J/g. The non-catastrophic expression
`M = projectile_mass * speed_km_s^2` also matches the clarification; changing
that speed to metres/second would introduce a serious error.

For a catastrophic 500 kg + 500 kg collision, the uncorrected cumulative law
predicts approximately 2,398,833 objects above 1 mm, 46,774 above 1 cm, and
912 above 10 cm. Bin truncation and mass correction modify the actual draws.
Millions of millimetre fragments from one large collision are therefore
expected under this empirical model. The large total alone does not identify
a power-law bug. This conclusion does not validate extrapolating the model to
every millimetre-on-millimetre impact or the numerical bin representation.

## Missing avoidance strongly seeds the cascade

`tools.collision.collision.get_collision_channels` applies `sigma*v/V` to every
enabled channel. Its configuration enables all six categories. There is no
avoidance factor for active spacecraft. At initialization this gives an expected
**7.02 active–active collisions per year**, before environmental evolution.

In a baseline run to year 20, seed 42, there are **116 active–active** and
**55 active–derelict** catastrophic collisions, plus other collision types.
This is a scenario with no collision avoidance, even for well-tracked payloads.
[Linares (2024), Sections 2.2 and 4.2](https://arxiv.org/html/2408.15025v1)
explicitly distinguishes avoidance of tracked objects from untracked fragments.
Its example scenario uses an active–inactive factor of 0.01 and zero for
active–active collisions.

I ran a related sensitivity control: zero active–active collisions and a 0.01
factor for active–derelict and active–debris channels with a debris lower edge
at least 10 cm. Smaller debris remains unmitigated. This uses a sharp size
boundary, not the paper's full size-dependent treatment. It is an optimistic
control, not a calibrated real-world avoidance policy.

Matched 20-year runs, with the same launches, drag, breakup law, and initial data:

| Seed | Current baseline debris | Avoidance control debris |
| --- | ---: | ---: |
| 42 | 20,168,905 | 4,446,624 |
| 43 | 11,157,428 | 3,209,630 |
| 44 | 26,246,948 | 497,335 |

All three controls reduce the population, by factors of 3.5–52.8. Three seeds
do not determine a precise effect size; the spread itself shows why one seed
is insufficient for physical forecasting. This is the strongest demonstrated
operational modeling issue in the audit.

Other isolated controls, all seed 42 and all stopped at year 20:

| Control | Final debris | Interpretation |
| --- | ---: | --- |
| Current baseline | 20,168,905 | Reference |
| Only >=1 cm projectiles can disable active spacecraft | 19,173,634 | About 5% lower; this alone does not solve growth |
| Disable debris–debris collisions | 16,378,824 | About 19% lower; dropping a physical channel is not a proposed fix |
| Multiply all atmospheric densities by ten | 2,669,263 | Sensitivity only; it also removes active spacecraft much faster |

The density control leaves only 6,772 active spacecraft, versus 20,076 in the
baseline. Its debris reduction cannot be attributed solely to clearing debris
more efficiently. None of these controls should be promoted into defaults
merely because it runs faster.

## Confirmed fragmentation mass error

In `fragmentation.py`, `crater_target` records the mass eroded from satellites
but never subtracts it from the surviving satellite. The fragments receive
that mass. Accounting for it in a diagnostic ledger does not conserve the
mass carried by the evolving state.

An isolated test of 1,000 non-catastrophic impacts by the default 3.16 mm,
24.84 mg projectiles created **2.45864 kg of state mass**. The recorded crater
mass was **2.45881 kg**; the small difference is fragment rounding. Each target
remained at its original reference mass. This reproduces the error without
launches, atmospheric decay, or subsequent collisions.

By year 20, the baseline's fragmentation stage has added a net **1,761 kg**,
approximately **0.011%** of the final 16.2-million-kg inventory. The bug is real
and should be fixed. This quantifies the mass error, not its effect on object
counts: small amounts of ejected mass can produce many fragments. A corrected
mass control is still needed to isolate its population effect. The avoidance
controls provide the stronger demonstrated population effect in this audit.

The existing mass-ledger test subtracts the recorded satellite crater term
when assessing closure. It therefore does not test conservation of the
actual closed population. Further, `entity_mass` reads static reference
masses, and atmospheric A/M uses static reference masses as well. The state
already supports tracked total mass, but those dynamics must actually use it
for erosion or supplied population-export masses to influence subsequent
physics. The new population importer preserves supplied masses in bookkeeping;
this audit shows that the legacy physics does not fully consume those masses.

## Atmospheric decay: correct equation, incomplete model

The implemented equation is

`dh/dt = -Cd * (A/m) * rho * sqrt(mu * (Re+h))`.

It matches Eq. 14 of [D'Ambrosio, Lifson and Linares (2022)](https://arxiv.org/html/2206.05345v1).
There is no missing factor of 1/2: that factor cancels when converting drag
power into the derivative of circular-orbit energy. The configured module uses
metres, seconds, kg/m^3, and m^2/kg consistently.

The sink is active. An exactly measured 20-year count ledger is:

| Term | Debris objects |
| --- | ---: |
| Initial | 348,157 |
| Net fragmentation additions, after consumption/remnants | 495,454,563 |
| Atmospheric removals through the lower boundary | 475,633,815 |
| Final | 20,168,905 |

About 96% of the gross generated count has already been removed. The failure
mode is not an absent atmospheric sink: large low-orbit breakup production
coexists with efficient low-orbit removal and high-orbit accumulation.

### Density reference check

I evaluated NRLMSISE-00 using the `gtd7d` effective drag density, converting
g/cm^3 to kg/m^3. The numerical comparison averages four seasonal dates, nine
equal-area latitude samples, and eight longitudes. F10.7 and its 81-day mean
are held at 70, 150, or 250 sfu, with Ap=4. These are synthetic solar
sensitivities, not observations or a solar forecast.

At 825 km the configured density is `9.84e-15 kg/m^3`; the comparison returns
`2.55e-15`, `1.27e-14`, and `6.96e-14` for the three flux levels. Thus it does
not reveal an orders-of-magnitude density unit error there. The fixed profile
omits the temporal variation needed for a long integration.
[NASA's model documentation](https://ccmc.gsfc.nasa.gov/models/NRLMSIS~00/)
lists altitude, location, time, solar flux, and magnetic activity as inputs.
**Its documented input altitude extends to 1,000 km.** The diagnostic CSV also
contains calculations at 1,125 and 1,525 km, explicitly marked outside that
range; those extrapolations do not validate the atmosphere at the main peak.

With the *configured* density law and A/M=0.316 m^2/kg, a continuous circular
orbit integration down to 200 km gives about 0.215 years from 525 km, 8.72 years
from 825 km, and 110 years from 1,125 km. These are calculations within our
assumptions, not measured lifetimes. Long high-altitude residence is qualitatively
consistent with [NASA's description of debris persistence above 1,000 km](https://sma.nasa.gov/sma-disciplines/orbital-debris/orbital-debris-history-of-orbital-debris).

### One-shell transport and operational spacecraft

The module samples departure with `p=1-exp(-|dh/dt|*dt/width)` and moves each
object down at most one shell. The actual mean discrete downward speed is
`width*p/dt`, which underestimates the prescribed speed when
`x=|dh/dt|*dt/width` is large. This is a numerical transport limitation.

For A/M=0.316 and the configured maximum dt of one million seconds, the exit
flux is only 1.18% of the corresponding continuous flux at 225 km, 91.1% at
525 km, 99.63% at 825 km, and 99.96% at 1,125 km. The low-altitude bottleneck
needs correction, but its local bias is negligible at the accumulating peak.
The existing large-dt transport test expects exactly one-shell movement even
for `dt=1e12 s`, so that test codifies the approximation rather than validating
long-timestep physical transport.

Also, active spacecraft are dragged downward without station-keeping. The
cited source-sink model keeps active satellites in their operational shells.
This changes the payload population and makes the ten-times-density control
especially confounded. Actual missions should be distinguished by their
station-keeping ability; automatically exempting every active object is also
an approximation.

## Fragment orbit and grid limitations

Every generated fragment is placed in its collision shell, with no ejection
velocity or eccentric orbit. [ESA's reference breakup implementation](https://github.com/esa/NASA-breakup-model-cpp/blob/ddd96572eb54a7a6402f9279adfdc96e4f8d36f7/src/breakupModel/simulation/Breakup.cpp)
includes ejection velocities. Its collision law has
`log10(delta_v[m/s]) ~ Normal(0.9*log10(A/M)+2.9, 0.4)`.

As an illustration, isotropic draws from that law at a circular 1,125 km orbit
with A/M=0.316 give a median delta-v around 282 m/s. A separate 200,000-draw
calculation puts approximately 26% of the new perigees below 600 km and 14.5%
below 200 km. Others go to higher orbits. This does not predict a net population
correction, but shows that keeping all fragments circular in one 50 km shell
can materially misrepresent concentration and lifetimes. A shell model can
approximate redistribution without becoming a full individual-orbit propagator.

The default grid has one full decade per small-debris size bin. Geometric
centres are not the count-weighted physical moments of the steep power law.
For example, the 1–10 mm bin is represented at 3.16 mm, while its power-law mean
length is approximately 1.98 mm. Combining the bin-centre sphere area with
the count-weighted [NASA SBM area relation](https://www.sciencedirect.com/science/article/abs/pii/S009457651400318X)
gives an area discrepancy around 2.5 times. This is not a universal 2.5-times
collision-rate correction: kernels and catastrophic thresholds depend on both
participants and their masses. Grid/moment convergence is required.

Finally, the default disables an active satellite after every qualifying
non-catastrophic hit, with the size threshold set to zero. [ESA's FAQ](https://www.esa.int/articles/space-debris-faq-frequently-asked-questions)
distinguishes whole-spacecraft damage from local/subsystem damage caused by
smaller particles. A hard 1 cm cutoff is a useful control, not a validated
lethality law. It has modest count impact in the present 20-year test, though
it substantially affects the active/derelict split and disposal capability.

## Recommended order of corrections and validation

1. Close the actual mass budget for cratering and use tracked masses in impact
   energy, fragment budgets, and drag. Test an isolated non-catastrophic event
   without treating crater mass as an external source.
2. Add explicit, size-dependent avoidance assumptions and distinguish controlled
   payloads from non-manoeuvrable objects. Run an ensemble against a published
   scenario before interpreting population growth as a forecast.
3. Correct transport for multiple shell crossings, distinguish station-kept
   spacecraft, and calibrate a density model over the full altitude range.
   Include solar sensitivities rather than tuning a density multiplier to
   obtain a desired runtime.
4. Add fragment orbital redistribution and check convergence of debris size/A/M
   moments. Retain the published fragment-number law unless controlled validation
   demonstrates a reason to change it.
5. Compare like-for-like thresholds: >=10 cm, >=1 cm, and >=1 mm separately, plus
   intact catastrophic collisions, mass inventories, creation flux, and removal
   flux. Do not use the all-size count or runtime as the physical validation metric.

The slowdown itself follows from increasing collision exposure: the controller
reduces dt as observed per-shell collision rates increase, requiring many more
steps. Histograms remain fixed-size arrays; the simulation does not allocate
one Python object per debris fragment. CSV output also grows with the step count.

## Reproduction and artifacts

```sh
.venv/bin/python scripts/diagnose_population_growth.py --years 20 --seconds 25
.venv/bin/python scripts/diagnose_population_growth.py --years 20 --seconds 25 --controls baseline avoidance --seed 43
.venv/bin/python scripts/diagnose_population_growth.py --years 20 --seconds 25 --controls baseline avoidance --seed 44
uv run --no-project --with nrlmsise00==0.1.2 python scripts/compare_density_reference.py
```

The diagnostic runs use normal physics and disable per-step CSV recording;
recording draws no random numbers. Each run starts independently and reaches
the same 20-year endpoint. Timings are not directly comparable with the recorded
five-minute probe. No acceleration code is used. NRLMSISE is installed only in
the transient uv environment; project dependencies are unchanged.

Raw experiment folders under `results/environment_inputs/`:

- `diagnosis_1796186981745540000`: seed 42, all five controls and isolated cratering.
- `diagnosis_1796187102775974000`: seed 43, baseline and avoidance.
- `diagnosis_1796187112824045000`: seed 44, baseline and avoidance.
- `diagnosis_1796187435565737000`: the count-ledger rerun adds exact atmospheric
  debris removals while reproducing seed 42's baseline populations.
- `density_reference.csv`: reference densities, with altitude-domain flags.
- `population_diagnosis.png`: visual comparison.

The diagnostic scripts executed successfully and pass Ruff. This is a model
audit with controlled numerical experiments, not a validation of the full
simulation against an observational or high-fidelity benchmark.
