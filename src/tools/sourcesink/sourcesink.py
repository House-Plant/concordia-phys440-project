"""Source-sink module: new satellite launches and post-mission disposal."""

import numpy as np

from tools.core.state import SimulationState


_SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


class SourceSinkModule:
    """Apply launch, retirement, and PMD processes to a SimulationState.

    The model follows the original Kessler implementation:
    1. Sample and add launches in each altitude shell.
    2. Retire active satellites using an exponential lifetime model.
    3. Remove satellites that successfully complete PMD; transfer failures
       from the active to the derelict population.

    Launches occur before retirement within a timestep, matching the original
    launches_and_pmd() function.
    """

    def __init__(self, module_config):
        self.config = module_config

        self.launch_rates_per_year = np.asarray(
            getattr(module_config, "launch_rates_per_year", 0.0),
            dtype=float,
        )
        if (
            self.launch_rates_per_year.ndim > 1
            or not np.all(np.isfinite(self.launch_rates_per_year))
            or np.any(self.launch_rates_per_year < 0)
        ):
            raise ValueError(
                "launch_rates_per_year must be a nonnegative finite scalar "
                "or 1-D array."
            )

        self.mean_operational_lifetime_years = getattr(
            module_config, "mean_operational_lifetime_years", None
        )
        self.pmd_compliance_fraction = getattr(
            module_config, "pmd_compliance_fraction", None
        )

        if self.mean_operational_lifetime_years is not None:
            lifetime = self.mean_operational_lifetime_years
            if not np.isfinite(lifetime) or lifetime <= 0:
                raise ValueError(
                    "mean_operational_lifetime_years must be positive."
                )
            compliance = self.pmd_compliance_fraction
            if (
                compliance is None
                or not np.isfinite(compliance)
                or not 0 <= compliance <= 1
            ):
                raise ValueError(
                    "pmd_compliance_fraction must be supplied between 0 and 1 "
                    "when an operational lifetime is configured."
                )
        elif self.pmd_compliance_fraction is not None:
            raise ValueError(
                "Configure mean_operational_lifetime_years before setting "
                "PMD compliance."
            )

    def step(self, state: SimulationState) -> None:
        """Apply source-sink events for the current simulation timestep."""
        dt_years = state.dt / _SECONDS_PER_YEAR
        if not np.isfinite(dt_years) or dt_years < 0:
            raise ValueError("Simulation timestep must be nonnegative and finite.")

        rng = state.rng("source_sink")
        shell_count = state.active_counts.shape[0]

        if self.launch_rates_per_year.ndim == 0:
            launch_rates = np.full(
                shell_count, float(self.launch_rates_per_year)
            )
        else:
            if self.launch_rates_per_year.shape != (shell_count,):
                raise ValueError(
                    "launch_rates_per_year must be a scalar or have one entry "
                    f"for each of the {shell_count} altitude shells."
                )
            launch_rates = self.launch_rates_per_year

        # SOURCE: add new active satellites, sampled independently per shell.
        for shell, annual_rate in enumerate(launch_rates):
            launch_count = int(rng.poisson(annual_rate * dt_years))
            if launch_count:
                state.add_satelites_new(
                    [(("active", shell, 0, 0), launch_count)]
                )

        # SINK: retire active satellites and apply post-mission disposal.
        # None leaves retirement/PMD disabled until scenario parameters are set.
        if self.mean_operational_lifetime_years is not None:
            retirement_probability = -np.expm1(
                -dt_years / self.mean_operational_lifetime_years
            )
            compliance = self.pmd_compliance_fraction

            for shell in range(shell_count):
                age_counts = state.get_satellite_age_counts("active", shell)
                active_total = int(age_counts.sum())
                retired_total = int(
                    rng.binomial(active_total, retirement_probability)
                )
                if retired_total == 0:
                    continue

                # Choose the age bins of the retirees without replacement.
                retired_by_age = rng.multivariate_hypergeometric(
                    age_counts, retired_total
                )
                entity = ("active", shell, 0, 0)

                for age_bin, retired_count in enumerate(retired_by_age):
                    retired_count = int(retired_count)
                    if retired_count == 0:
                        continue

                    successful_pmd = int(
                        rng.binomial(retired_count, compliance)
                    )
                    failed_pmd = retired_count - successful_pmd

                    if failed_pmd:
                        state.derelict_satelites_active(
                            [(entity, failed_pmd)],
                            ages=[age_bin],
                        )
                    if successful_pmd:
                        state.remove_satelites(
                            [(entity, successful_pmd)],
                            ages=[age_bin],
                        )

        # Keep age-bin progression in the shared state implementation.
        state.advance_ages_satelites()
