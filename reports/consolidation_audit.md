# Consolidated simulation layout

The user-facing modes are individual, tau and full. The cleanup moves existing
implementations rather than modifying their physics. See README for paths.

- Individual and tau select the same original-based pair processing and
  individual breakup sampling. The middle mode adds guarded Poisson collision
  leaps only. Full selects the unchanged former accelerated backend.
- Original handmade collision, fragmentation, atmosphere, collision_opt and
  collision_opt_2, fragmentation_opt/2/3 are preserved in reference/ with
  historical configs. Shared original physical methods remain explicit
  dependencies of full mode; no duplicate acceleration folder is retained.
- All three modes use one physical configuration and common controller policy.
  The former handmade controller settings remain available in reference/config.
- Recorder has a single implementation; full retains simulation_fast.csv.
  Source/sink remains unchanged. Default controller selects full.
- Previously generated CSV files are unaffected. Python pickles made before
  relocation embed old module paths and must be loaded at their original
  commit. No compatibility package is retained to avoid duplicating the tree.

Numerical caveats: individual sampling does not eliminate operator splitting,
histogram closure or frozen within-stage mass classification. Tau leaping
adds frozen-rate Poisson channel draws subject to the existing expected
exposure guard. Full also uses calibrated aggregate cloud moments and
production scheduling. See acceleration_assumptions.md and
minimal_backend_audit.md for original physical assumptions and measured
benchmark provenance.
