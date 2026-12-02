"""Source-sink default configuration."""

module_name = "tools.sourcesink.sourcesink"

# Payload traffic, calibrated to complete SATCAT launch years. See
# reports/environment_inputs.md. Options: none, constant, linear, moderate, high.
# Constant is the historical-repeat control; growth scenarios are sensitivities.
launch_scenario = "moderate"
launch_history_path = "data/raw/satcat.csv"
launch_history_years = (2023, 2024, 2025)
# Fixed planned lifetime, retained as a scenario assumption (not a fleet fit).
# Ages are since launch, not since becoming derelict; None disables retirement.
# Real mission/constellation lifetimes vary: ESA (2026), Sec. 7.2:
# https://www.sdo.esoc.esa.int/publications/Space_Environment_Report_I10R1_20260908.pdf
operational_lifetime_years = 15
# IADC-compliant benchmark: 90% success, NOT observed global compliance.
# ESA (2026), Sec. 7.2 uses 90% as its mitigation target/reference scenario.
# Historical MOCAT controls use 40% for non-constellations, 90% for constellations:
# https://arxiv.org/html/2408.15025v1#S4.SS2 . Our pooled payloads lack those labels.
pmd_compliance_fraction = 0.90
