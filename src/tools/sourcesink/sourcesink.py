"""Source-sink module: launches, mission completion, and post-mission disposal."""

import numpy as np

from tools.core.state import SimulationState


_SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


class SourceSinkModule:
    """Apply source and sink processes to the shared simulation state.

    Launches are sampled independently in each altitude shell. Active satellites
    are retired with an exponential lifetime model; retired satellites are either
    removed (successful PMD) or transferred to the derelict population.

    The module deliberately uses the SATCAT interpreter's population convention:
    payloads are active or derelict satellites, while every non-payload object
    (including rocket bodies) belongs to the debris population.
    """

    def __init__(self, module_config):
        self.config = module_config

        self.launch_rates_per_year = getattr(
            module_config, "launch_rates_per_year", 0.0
        )
        self.mean_operational_lifetime_years = getattr(
            module_config, "mean_operational_lifetime_years", None
        )
        self.pmd_compliance_fraction = getattr(
            module_config, "pmd_compliance_fraction", None
        )

        rates = np.asarray(self.launch_rates_per_year, dtype=float)
        if rates.ndim > 1 or not np.all(np.isfinite(rates)) or np.any(rates < 0):
            raise ValueError("launch_rates_per_year must be a nonnegative finite scalar or 1-D array.")
        self.launch_rates_per_year = rates

        lifetime = self.mean_operational_lifetime_years
        compliance = self.pmd_compliance_fraction
        if lifetime is not None:
            if not np.isfinite(lifetime) or lifetime <= 0:
                raise ValueError("mean_operational_lifetime_years must be positive.")
            if compliance is None or not np.isfinite(compliance) or not 0 <= compliance <= 1:
                raise ValueError(
                    "pmd_compliance_fraction must be supplied between 0 and 1 "
                    "when an operational lifetime is configured."
                )
        elif compliance is not None:
            raise ValueError(
                "Configure mean_operational_lifetime_years before setting PMD compliance."
            )

    def step(self, state: SimulationState) -> None:
        """Advance source/sink processes by the current timestep."""
        dt_years = state.dt / _SECONDS_PER_YEAR
        if dt_years < 0:
            raise ValueError("Simulation timestep must be nonnegative.")

        rng = state.rng("source_sink")
        shell_count = state.active_counts.shape[0]

        if self.launch_rates_per_year.ndim == 0:
            launch_rates = np.full(shell_count, float(self.launch_rates_per_year))
        else:
            if self.launch_rates_per_year.shape != (shell_count,):
                raise ValueError(
                    "launch_rates_per_year must be a scalar or have one entry "
                    f"for each of the {shell_count} altitude shells."
                )
            launch_rates = self.launch_rates_per_year

        # Source: launch new active payloads in each shell.
        for shell, annual_rate in enumerate(launch_rates):
            launches = int(rng.poisson(annual_rate * dt_years))
            if launches:
                state.add_satelites_new([(("active", shell, 0, 0), launches)])

        # Sink: retire active payloads, then apply post-mission disposal.
        # None means the lifetime/PMD process has not yet been parameterized.
        if self.mean_operational_lifetime_years is not None:
            retirement_probability = -np.expm1(
                -dt_years / self.mean_operational_lifetime_years
            )
            compliance = self.pmd_compliance_fraction

            for shell in range(shell_count):
                age_counts = state.get_satellite_age_counts("active", shell)
                active_total = int(age_counts.sum())
                retired_total = int(rng.binomial(active_total, retirement_probability))
                if retired_total == 0:
                    continue

                # Select the retirees' age distribution once, then split those
                # same retirees into successful and failed disposal outcomes.
                retired_by_age = rng.multivariate_hypergeometric(
                    age_counts, retired_total
                )
                for age_bin, retired_at_age in enumerate(retired_by_age):
                    retired_at_age = int(retired_at_age)
                    if retired_at_age == 0:
                        continue

                    disposed = int(rng.binomial(retired_at_age, compliance))
                    failed_disposal = retired_at_age - disposed
                    entity = ("active", shell, 0, 0)

                    if failed_disposal:
                        state.derelict_satelites_active(
                            [(entity, failed_disposal)],
                            ages=[age_bin],
                        )
                    if disposed:
                        state.remove_satelites(
                            [(entity, disposed)],
                            ages=[age_bin],
                        )

        # Age histograms advance using the state's configured age-bin width.
        state.advance_ages_satelites()
