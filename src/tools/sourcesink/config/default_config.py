"""Source-sink default configuration."""

module_name = "tools.sourcesink.sourcesink"

# Launch rate can be a single annual rate shared by all altitude shells, or a
# 1-D array with one annual rate per shell. Set to zero until launch scenarios
# are selected.
launch_rates_per_year = 0.0

# Leave these unset until the operational lifetime and PMD scenario are chosen.
# Retirement is disabled while mean_operational_lifetime_years is None.
mean_operational_lifetime_years = None
pmd_compliance_fraction = None
