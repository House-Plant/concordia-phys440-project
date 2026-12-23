# Experimental setup: verified parameter sheet

These values describe the saved main experiment, rather than the generic default configuration. The main results used the full optimized backend. The additional convergence study uses the public individual/tau pair and is a separate, ongoing validation experiment.

## Main experimental design

| Parameter | Value used |
| --- | --- |
| Initial reference date | 24 November 2026 |
| Spatial domain | 200–2000 km altitude; 36 spherical shells, each 50 km thick |
| State populations | Active payloads, derelict payloads, and debris; integer counts and parallel tracked-mass arrays |
| Satellite age grid | 100 one-year bins; edges 0–100 years |
| Debris length-bin edges | 0.001, 0.01, 0.1, 1, 10, 100 m: five bins |
| Debris area-to-mass-bin edges | 0.001, 0.01, 0.1, 1, 10 m²/kg: four bins |
| Initial active satellites | 16,541 |
| Initial derelict satellites | 1,697 |
| Initial debris ≥1 mm | 52,016,044 |
| Initial debris breakdown | 51,667,887 at 1–10 mm; 336,964 at 1–10 cm; 11,193 catalogue non-payload objects assigned to the large-debris population |
| Initial debris ≥1 cm / ≥10 cm | 348,157 / 11,193 |
| Initial-population sources | Checked-in SATCAT snapshot plus `data/raw/esa/leo_density_2026.csv` statistical background |
| Launch scenario | Linear payload traffic: R(t) = 4400 + 998.5t payloads/year; t is elapsed simulation years |
| Launch altitude allocation | Fixed shell weights from the 2025 payload-launch histogram |
| Launch sampling | Independent Poisson counts per shell, using the integrated rate over each step |
| Launch durations | 30 or 50 years |
| Subsequent launch rate | Zero for the following 100 years |
| Total simulation durations | 130 or 150 years |
| PMD fractions | 0.90, 0.95, 0.99 |
| Planned operational lifetime | 15 years, applied through the one-year age grid |
| Successful PMD | Immediate removal at retirement; no manoeuvre/deorbit-delay propagation |
| Failed PMD or collision-induced mission loss | Derelict population; no later PMD retry, with atmospheric removal still enabled |
| Baseline realizations | 10 per launch-duration/PMD combination; seeds 42–51 |
| Main baseline sample size | 2 launch durations × 3 PMD levels × 10 seeds = 60 runs |
| Exact analysis boundaries | Launch cutoff; 50 years after cutoff; 100 years after cutoff |
| Late analysis windows | Years 80–130 for the 30-year launch case; years 100–150 for the 50-year case |
| Main observables | Global debris ≥1 mm, ≥1 cm and ≥10 cm; intact populations; catastrophic intact-object events; signed production/removal budgets |

The main dataset contains ten independent seeds per condition, with the same seed labels reused across conditions. Treat the total as 60 trajectories, not 60 independent replicates of a single setting. Six seed-42 reproductions verified the archived implementation; they do not increase the independent sample size. The 30- and 50-year scenarios also differ in their final launch rate and cumulative traffic, rather than representing equal rates sustained for different times.

Expected launch totals are 581,325 and 1,468,125 payloads. Cutoff rates are 34,355 and 54,325 payloads/year. These are the integral and endpoint of the chosen scenario rate, not exact realized launch counts or forecasts. Future rocket bodies and mission-related launch debris are not added by this payload source.

## Fixed physical inputs and modelling choices

| Parameter | Value used |
| --- | --- |
| Earth radius | 6,371,000 m |
| Earth gravitational parameter | 3.986004418 × 10¹⁴ m³/s² |
| Representative active/derelict mass | 500 kg for each class |
| Representative active/derelict collision radius | 1 m; this is a radius, not a diameter |
| Representative active/derelict drag area | 4 m² |
| Drag coefficient | 2.2 for satellites and debris |
| Relative collision speed | 10,000 m/s in every shell |
| Collision categories | All six unordered active/derelict/debris pair types enabled |
| Active–active avoidance | Probability 1.0 |
| Active–inactive avoidance | 0.99 / [1 + exp(−25(r − 0.3))], where inactive-object radius r is in metres |
| Inactive–inactive avoidance | Zero |
| Catastrophic specific-energy threshold | 40,000 J/kg = 40 J/g; Q = (1/2)m_p v²/m_t |
| Fragment size law | N(≥L) = 0.1 M^0.75 L^−1.71, with mass in kg and length in m |
| Catastrophic reference mass | Target plus projectile mass |
| Noncatastrophic reference mass | Projectile mass × [speed in km/s]², subject to available-mass handling |
| Power-law cloud cutoff | 1 m, also restricted by the parent-size cap; the mass-correction step can add larger admissible fragments |
| Fragment-count setting | `fixed`: expected SBM total with stochastic rounding, rather than independent Poisson fragment counts per bin |
| Breakup mass correction | Enabled; parent-size limit enabled; added fragments constrained by the breakup mass budget |
| A/M tails | Assigned to the end bins rather than discarded |
| A/M quadrature | Five subintervals per length bin |
| Noncatastrophic mission-loss probability anchors | 0.0001 at 1 mm, 0.1 at 1 cm, 1 at 10 cm; log-size/log-probability interpolation with endpoint clamping |
| Additional projectile-length disabling cutoff | 0 m; size-dependent probabilities still apply |
| Fragment location | Collision's original shell; no breakup delta-v redistribution |
| Atmospheric density | ρ(h) = 2.789 × 10⁻¹⁰ (200,000/h)^7.235 kg/m³, with altitude h in metres, evaluated at shell centres |
| Atmospheric variability | Static profile; no time-dependent solar/weather forcing |
| Atmospheric transport | Binomial downward shell transitions, p = 1 − exp(−|dh/dt| Δt/Δh); at most one shell per step |
| Lower-boundary removal | Objects crossing below the 200 km model boundary are removed |
| Collision geometry | Uniform mixing within each spherical shell; debris collision radius is half the representative characteristic length |
| Debris representatives | Geometric bin-centre lengths and A/M values; reference area πL²/4 and reference mass area/(A/M) |

Avoidance of active–inactive collisions is size-dependent: 99% is its upper limit, not a universal success probability for every fragment. The disabling probabilities are conditional on a noncatastrophic impact, not probabilities per year. The 500 kg satellite mass is nominal; tracked masses can decrease through cratering. Atmospheric transport uses the reference drag properties, applies to active and derelict objects as well as debris, and includes no active station-keeping. PMD, service lifetime, representative properties and the atmospheric profile are model inputs; they should not be presented as measured fleet-wide averages.

The statistical 1–10 mm initialization uses the same altitude-profile shape as the statistical 1–10 cm background, scaled by 230 million/1.5 million = 153.3333. Its length/A/M allocation uses the breakup-model closure. The integrated population inside the simulated domain is the 52.016 million listed above; the scaling totals are not inserted wholesale into the grid.

## Numerical settings for the main results

| Parameter | Value used |
| --- | --- |
| Backend | `full_config.py`, optimized collision and fragmentation implementations |
| Initial / minimum / maximum outer step | 1,000 / 10 / 62,500 s |
| Step policy | Adaptive controller, capped at 62,500 s (17.36 h), with explicit phase/end clipping |
| Collision-count control | n = 10¹²; alpha = 0.5; inactive as a limiting cap in the measured regimes |
| Collision-rate history window | 625,000 s, retained unchanged when only the step cap is varied |
| Collision tau leaping | Enabled for eligible inactive–inactive channels; active-object channels use SSA |
| Default tau exposure guard | Epsilon = 0.005; an expected inventory/mass exposure criterion, not a 0.5% final-population error bound |
| Leap eligibility threshold | At least 32 expected events in a channel during the actual outer step |
| Noncatastrophic surviving-target reuse | Enabled, including in the individual/tau verification pair |
| Bulk fragmentation responses | Enabled for eligible inactive, small-reference-mass breakup batches |
| Bulk breakup threshold / mass limit | 128 breakup events / 10 kg upper reference-mass limit |
| Response-table resolution setting | 64 nodes per mass doubling |
| Response calibration sample setting / seed | 32,768 / 731 |
| Shell-worker setting | Up to four workers in full mode |
| Archived baseline output interval | Nominally 1/12 Julian year = 2,629,800 s; snapshots occur after a completed step meets the interval |
| New full-run diagnostic output interval | Nominally one Julian year; explicit boundary snapshots retained |
| Time unit | One Julian year = 365.25 days = 31,557,600 s |
| Random-number generator | NumPy PCG64, separately seeded component streams; full-mode fragmentation also uses separate shell streams |

Recording frequency is independent of the integration step: monthly output does not mean monthly timesteps. Newly created fragments enter subsequent collision stages, rather than participating immediately during the current collision stage. Collision, fragmentation and atmospheric updates are sequential.

## Additional convergence/equivalence design (running study)

| Parameter | Full-horizon verification | Conditional verification |
| --- | --- | --- |
| Models compared | Public `individual` and `tau` modes | Same pair |
| Shared breakup treatment | Individual mass-corrected clouds; aggregate responses disabled; original pair loop | Same |
| Physical scenario | 50 linear-launch years + 100 no-launch years; 90% PMD | No new launches; common evolved starting populations from that scenario |
| Starting conditions | Fresh catalogue/background initialization | Saved year-100 and year-150 states of full-backend seed 42 |
| Outer step caps | 62,500 and 15,625 s | 62,500, 31,250, 15,625, 7,812.5 s |
| Default epsilon | 0.005 | 0.005 |
| Guard-refinement values | — | 0.0025, 0.00005, 0.0000005, additionally at caps 62,500 and 15,625 s |
| Realizations per setting | 16 per mode at the default cap; eight per mode at the quarter cap | 128 per state/mode/cap/epsilon cell |
| Seeds | 20000–20015 default; 20000–20007 quarter | 10000–10127 |
| Duration | 150 years | 6,250,000 s ≈ 0.19805 years per continuation |
| Planned total | 48 full trajectories | 28 cells; 3,584 continuations |
| Main comparison statistic | Ratio of arithmetic means minus one | Same, plus normalized differences in mean population changes |
| Uncertainty | Paired bootstrap over seed blocks; 20,000 resamples; 95% intervals | Same |
| Working equivalence criterion | ±5% mean-population ratio band; ±10% sensitivity band | Same endpoint bands; secondary ±10% increment band |

These are the planned ensemble sizes, not a declaration that all jobs have completed. Timing-pilot seeds 9000/9001 are excluded. Shared seed labels preserve a statistical pairing but do not establish identical physical paths or a shared-Poisson coupling. The finest non-leaping step is a numerical reference, not an exact continuous-dynamics solution.

## Native pySSEM comparison, if described

The plotted reference uses a 1 mm debris cutoff and the observable inactive = derelict satellites + debris ≥1 mm. The freshly reproduced 50-year/90% reference uses pySSEM `0.1.dev465`, BDF, relative and absolute tolerances 10⁻⁶, maximum step one year, annual output, and calibration seed 731. A control sets both tolerances to 10⁻⁷. Five other conditions use saved native outputs. Population/species mapping, retirement and breakup prescriptions differ; nominally matched traffic/PMD does not make the implementations identical.

## Optional exploratory screens

The wider study also contains one-seed screens (seed 42) at collision speeds 8/12 km/s, density multipliers 0.5/2, service lifetimes 5/30 years, small-background multipliers 0.5/2, active–inactive maximum avoidance 0.95/1, and disabled debris–debris collisions or mission-loss handling. Spatial screens use 25/100 km shells and 0.5-year age bins. Separate constant/logistic launch and no-launch controls exist. Include these settings only if those results are actually discussed; their single-seed outcomes are not ten-seed sensitivity ensembles. Exact archived case settings are retained in `experimental_setup_values.json`.

## What to put in the paper

Put the main scenario grid, initial populations, spatial/size grid, launch law, PMD/lifetime assumptions, ten-seed design and timestep policy in Experimental Procedure. Put fixed collision/fragmentation/drag constants beside their equations in Algorithm Development, or in a compact parameter table. Put the additional validation matrix in a separate numerical-verification paragraph. Give observable definitions and aggregation conventions in Data and Calculations. The main figures use per-run growth ratios summarized by medians and 10th–90th realization percentiles; the new mean-equivalence intervals have a different statistical meaning.

Use `source/experimental_parameters.tex` for a compact main-setup table and `source/convergence_parameters.tex` for the validation design. Both need `\usepackage{longtable,booktabs}`. The existing report and its section bodies have not been overwritten.

Provenance: saved baseline `environment.csv`; `results/final_analysis_20261221/cases/growth_baseline_g50_p0.9_s42/metadata.json`; shared physical, collision and fragmentation settings; and the locked convergence plans. Exact metadata blocks and source hashes accompany the JSON export.
