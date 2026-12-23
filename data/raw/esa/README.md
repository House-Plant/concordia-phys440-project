# ESA debris density input

`leo_density_2026.csv` is numerical data extracted from the vector curves in
Figure 2.9, printed page 31, of [ESA's Annual Space Environment Report,
issue 10.1, 8 September 2026](https://www.sdo.esoc.esa.int/publications/Space_Environment_Report_I10R1_20260908.pdf).
The population epoch is **1 February 2026**. Attribution: ESA Space Debris Office.

Source PDF SHA-256:
`de4e108156a9daab1aa4d59c37aacc409d413ff6848920604d084d94e7840a45`

The three density columns have units **objects/km^3**, with cumulative thresholds
above 1 cm, above 10 cm, and above 10 cm excluding manoeuvrable objects.
There are 72 equally spaced altitude samples. We represent each as a constant
density over the surrounding 25 km interval, from 200 to 2,000 km. Values come
from the actual plotted vector coordinates, converted using the labelled linear
altitude and logarithmic density axes; they are not fitted Gaussian profiles.
The available decimal places describe extraction precision, not measurement
accuracy. This is a transcription of a published figure, not a MASTER export.

The extraction script is retained on the `report_finalization` branch. This
minimal branch includes the resulting input CSV and its provenance only.

The default interpreter subtracts the **all-object** above-10-cm density from
the **all-object** above-1-cm density before integrating over shell volumes.
Thus active and inactive large satellites cancel within the statistical
background. The resulting 1–10 cm population is added to SATCAT.

The 1–10 mm background is approximated by scaling these **local densities** by
`230 million / 1.5 million`, the February 2026 MASTER-8 global size counts in
[ESA's statistics, updated 17 November 2026](https://sdup.esoc.esa.int/discosweb/statistics/).
This assumes the two size decades share the same altitude profile; it does not
put all 230 million global objects into our LEO grid. The default grid receives
**51,667,887** millimetre objects, alongside **336,964** centimetre objects.
Different size-dependent drag histories make the shared-profile approximation
uncertain. A joint MASTER/ORDEM export should replace it when available.

The report supplies no joint size/altitude/area-to-mass table. Within each decade,
the interpreter uses the existing NASA Standard Breakup Model cumulative size
law, proportional to `L^-1.71`, and its size-conditioned area-to-mass law.
See [Johnson et al., 2001](https://doi.org/10.1016/S0273-1177(01)00423-9)
and [ESA's description of its fragmentation model](https://fragmentation.esoc.esa.int/home/modelling).
Applying a fresh-fragment distribution to the surviving debris environment is
a closure assumption: drag changes the population over time. Area-to-mass tails
are assigned to the end bins, matching the existing fragmentation convention.
The state's existing representative sizes/masses remain in use.

Coverage limits:

- The millimetre population is an approximation, not a measured altitude profile.
  Pass `millimetre_to_centimetre_ratio=0` to `read_debris_background` for the
  previous missing-millimetre control. No sub-millimetre population is inferred.
- Large non-payload SATCAT objects retain the existing single-size/single-A/M
  approximation. This includes rocket bodies and remains a serious limitation
  for the mass inventory. Catalogue objects are assumed to be at least 10 cm
  for combining these populations; individually tracked smaller pieces could
  otherwise overlap the statistical background.
- SATCAT's November 2026 snapshot and the February 2026 statistical background
  have different epochs. This is a mixed-epoch starting environment, not a
  reconstructed MASTER population at the simulation reference date.

For a future full population export, see `population_interpreter.py` and
the optional `initial_debris_population_path` core configuration setting. A real joint export
can replace the entire debris initialization without changing physics modules.
