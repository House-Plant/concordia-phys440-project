# Review of the current report and presentation

Existing documents were reviewed without editing them. The current report is
`reports/PHYS_440_Kessler_Syndrome_Final_Project_Report/main.tex`. The newest
presentation source is
`reports/Concordia_University_LateX_Presentation_Template_master/ConcordiaUniversityLatexPresentation.tex`.
The older `reports/latex_docs/running_powerpoint.tex` is a different draft.

## The most important changes to make when editing is authorized

1. **Reconcile the research question with the experiment actually performed.**
   The report abstract and procedure still promise 200-year, altitude-controlled
   experiments and a 50% cascade threshold. The principal completed ensemble is
   six whole-LEO settings: 30/50 years of linear launches, then 100 years without,
   at 90/95/99% PMD. It supports conditional growth and collision comparisons.
   The regional analysis does not independently control initial populations or
   launches at 350, 550 and 1200 km. No measured altitude-dependent critical
   compliance fraction should appear in the abstract or conclusions.
2. **Describe the implementation used to obtain the results.** The collision
   methods currently explain individual waiting-time/channel SSA. Full mode also
   uses guarded Poisson tau leaps and calibrated aggregate breakup responses.
   Include those approximations, their controls, and the convergence results.
   The 62,500 s maximum step is about 17.36 hours, not one month. Recording
   intervals are separate from physics timesteps. Individual mode is not an
   exact solution of coupled continuous orbital dynamics.
3. **Replace claims of avoided cascades with the measured diagnostic.** Century
   net growth, final-50-year mean change and catastrophic intact-object collision
   rates describe different things. A falling count over one chosen century
   does not prove that the cascade probability is zero.
4. **Keep size thresholds and statistical summaries visible.** Total debris
   above 1 mm is primarily millimetre fragments. A ≥10 cm literature curve is a
   different observable. Identify medians versus means, the analysis interval,
   the number of seeds, and whether error bars are seed percentiles or a
   confidence interval. Physical sensitivity is not included in seed bands.
5. **Treat the pySSEM discrepancy as unresolved.** A factor of about 310 at the
   strongest setting is reproducible. It is not isolated evidence of stochastic
   amplification. Shared-cutoff initialization matches mapped inventories; it
   cannot retain all ages, shell-dependent pooled masses and A/M distributions
   in the native species representation.

## Slide-specific review (frame numbering after compiling the current source)

| Frame / TeX location | Finding | Suggested replacement or action |
| --- | --- | --- |
| 37, around line 1108 | The illustrative 200-year history is a single curve, with no seed/scenario/caption provenance on the slide. “Rare until 125 years” reads as a universal onset. | Label the exact launch projection, PMD, seed and size cutoff, or replace it with the verified ensemble history. Call the apparent onset a property of that realization. |
| 38, around line 1115 | Growth-factor figure is useful, but “only 99% makes debris decline” leaves population size and summary statistic ambiguous. | “For ≥10 cm debris, 30 years of launches and 99% PMD produced century net decline in all ten baseline realizations; all 50-year conditions grew over that century.” |
| 39, around line 1122 | The displayed medians are correct, but the sentence gives the 30-year starting rate and does not clearly state the 50-year starting rate. The two panels also have different vertical scales. | “Median late intact-object catastrophes fell from 0.45 to 0.06/yr after 30 launch years, and from 8.66 to 0.39/yr after 50.” Retain the explicit panel scales. |
| 40, around line 1129 | “At our current rate” understates the linear-growth experiment; “avoids a collision cascade” exceeds the evidence. | “The 30-year/99% condition has negative mean late ≥10 cm balance. The launch scenario begins at 4,400 payloads/yr and grows linearly; this is an extrapolation, not a fixed present-day traffic rate.” |
| 41, around line 1136 | The image is from a study completed in 2012, published in 2014. It is a qualitative comparison with different traffic, disposal and collision assumptions. | Cite Liou (2014), study completed 2012. Add “qualitative context; scenarios are not matched.” Use the full model name, Low Earth orbit-to-Geosynchronous orbit ENvironment Debris model. |
| 43, around line 1147 | The figure reports all inactive objects, which is appropriate for native pySSEM. The long red sentence is crowded near the footer. | Use a short finding: “The independent native reference predicts much lower late inactive populations; the implementations retain different closures.” Move caveats into the speaking notes or a second slide. |
| 44, around line 1169 | “Same NFL state” implies complete dynamical equivalence. The mapping cannot preserve that. | “References initialized from a verified mapping of the stochastic launch-cutoff population still diverge.” Name the age/mass/A/M information lost in mapping. |
| 45, around line 1190 | 8.79 billion versus 28.4 million, and the approximate 310× ratio, are supported. The expectation inequality alone does not explain the size of the discrepancy. | Keep the numbers and label the listed explanations as candidates; include the actual numerical sensitivity findings before discussing stochastic feedback. |
| 46, around line 1210 | The century-growing counts and late-window means are correct, and their distinction is already in the fine print. The uncertainty is missing. | State that 10/10 has Wilson 95% interval 0.722–1.000 and 0/10 has 0.000–0.278 for the finite-horizon proxy. Replace “Next: sensitivity” with completed study findings and their limits. |
| 47 | Generic considerations repeat previous caveats. | Use this slot for numerical convergence and a second slide for the strongest physical sensitivities. |

Methods slides also need a few precise qualifications:

- Frames 18/21 repeat the count-equality notation issue described below: use
  population identity, rather than equality of counts, for self-pair correction.
- Frame 22 explains individual SSA, but the results use full mode with guarded
  Poisson batches and aggregate breakup responses. Add that distinction.
- Frame 23's “99% avoidance” must be identified as a maximum of a radius-dependent
  curve. Figure 14 in the new study shows the actual size dependence and the
  separate conditional disabling law at the geometric bin representatives.
- Frame 26 displays a strict per-cloud mass inequality, while frame 29 itself
  shows individual mass ratios above one. The algorithm closes represented mass
  in expectation with stochastic residual deposition; revise the strict claim.
- Frames 27–29 test particular breakup distributions/settings, including a
  1 cm-cutoff exponent example. These checks support those sampled laws, not
  the entire 1 mm production backend or its aggregate approximation.
- The controller supports adaptive count-based stepping, but the selected
  production count cap is effectively inactive. It is not a trajectory-error
  tolerance; the maximum timestep needs its own convergence study.

The new, explicitly configured constant-launch 200-year realization ends with
29,038 active satellites and 163,740,235 debris objects at least 1 mm long. It
does not reproduce the active-fleet collapse described on frame 37. The legacy
image needs its own input/version provenance, or should be replaced with new
Figure 17 and its stated 4,400-payload/year, 90% PMD, seed-42 conditions. This
single replacement example also does not determine a general collapse/onset time.

## Report-specific findings

- **Build blocker:** the original report fails at line 252 with unknown float
  option `H`; `float` is not loaded. `graphicx` and `multirow` are also needed by
  the table/image code but are absent from the preamble. The referenced
  `random_number_collision.png` is not in the report directory. A separate
  preview under `results/final_analysis_20261221/report_build/` supplies these
  packages and the presentation-picture search path without changing the report.
- The abstract, computational-tools section, architecture and experimental
  procedure still contain future-tense plans. Results and Discussion are empty.
  Replace promised outcomes with the experiment actually run and measured limits.
- The introduction contains literal editorial placeholders for LEGEND's name,
  citations and a reviewer note. These should not survive the final report.
- The atmosphere discussion presents a local exponential density example, while
  the implemented default uses a power law with fixed normalization/exponent.
  State the actual density equation and distinguish its provenance from that of
  the circular-orbit drag equation. There is no solar-cycle variability.
- The active/derelict/debris description should reflect the implemented joint
  length/A/M histograms and age-resolved satellites, rather than only four coarse
  categories. Satellites use 500 kg, 1 m collision radius and 4 m² drag area in
  this model; catalogue object counts do not make these measured properties.
- State that fragments are deposited into the collision shell without ejection
  velocity/orbit redistribution. Satellite drag lacks active station-keeping.
- Distinguish a planned 15-year operational lifetime from a disposal-timescale
  rule. PMD success is an immediate-removal model assumption, with no later retry
  for failed/disabled derelicts.
- The methods should include surviving inactive-target reuse, the conditional
  nature of individual SSA, stochastic mass correction, response-table
  calibration, and the operator order source → collision → fragmentation → drag.
- The collision-channel table at line 252 uses `N_A = N_B` versus `N_A != N_B`
  to distinguish self and distinct channels. This is a population-identity
  distinction, not a test of numerical count equality. Use `A = B` for the same
  resolved population cell and `A != B` for distinct cells. Debris–debris includes
  pairs of different length/A/M cells as well as self pairs.
- A power-law exponent check should state whether it tests the raw breakup law
  or the final mass-corrected, parent-capped cloud. Those corrections alter the
  finished size distribution; its slope need not remain exactly -1.71 over all
  bins. The plotted verification images need the same distinction.
- Small-debris initialization includes a scaled millimetre approximation, a
  coarse size/A/M closure and mixed catalogue/profile epochs. Discuss these as
  input assumptions. Do not reuse older diagnosis reports as if their old
  missing-avoidance and mass-bug findings described the present full backend.
- Main PMD conclusions need the ten-seed ensemble table; single-seed physical
  screens belong in a sensitivity section with explicit sample-size limits.

## Rendering and build observations

The saved PDF beside the newest presentation TeX was the original 17-page
university template; the older PDF in `latex_docs` had placeholders. A new
review compile was saved under `results/final_analysis_20261221/slides_build/`
(50 pages on the first pass; 51 after the bibliography passes).
The original files were not replaced. The initial compile showed unresolved
citations and total-page numbers from a single pass. The separate review build
was subsequently processed with biber and repeated LaTeX passes. It still has
overfull vertical boxes on several methods frames and a missing logo-file
warning. Image names such as
`Results2.PNG` are referenced as `Results2.png`; that works on this Mac's
case-insensitive filesystem but can break on a Linux build.

The report preview with the explicitly supplied packages/image path compiles to
16 pages with biber and repeated LaTeX passes. Its original source still has the
build blockers described above. The preview also exposes long unbreakable code
names near lines 471–472 that overflow the text margin; shorten that planned-API
paragraph or use breakable code formatting when editing is authorized.

## Suggested results/discussion speaking order

1. Define the six conditions and the two growth windows.
2. Show size-resolved histories and the ten-seed ≥10 cm table.
3. Explain the late fragmentation/removal budget and the effect of prior launches.
4. Show numerical sensitivity, then physical/launch sensitivity with their sample sizes.
5. Show regional patterns without claiming an isolated altitude threshold.
6. Present the reproducible pySSEM discrepancy and mapping/model limitations.
7. End with the supported conditional finding and the remaining convergence and
   physical-validation limits.

Primary context checked for this review:
[MOCAT small-debris study](https://arxiv.org/abs/2408.15025),
[NASA PMD/LEGEND study](https://ntrs.nasa.gov/citations/20150003819),
[NASA impact-risk assumptions](https://ntrs.nasa.gov/citations/20240003484).
