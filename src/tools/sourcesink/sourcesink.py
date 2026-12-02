"""Launches, age-based retirement, and post-mission disposal."""

import numpy as np

from tools.core.controller import PROJECT_ROOT
from tools.core.state import SimulationState
from tools.sourcesink.projections import LaunchProjection

_SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


class SourceSinkModule:
    def __init__(self, module_config):
        self.config = module_config
        self.launch_projection = None
        self.launch_rates_per_year = np.asarray(
            getattr(module_config, "launch_rates_per_year", 0.0), dtype=float
        )
        self.operational_lifetime_years = getattr(
            module_config,
            "operational_lifetime_years",
            getattr(module_config, "mean_operational_lifetime_years", None),
        )
        self.pmd_compliance_fraction = getattr(
            module_config, "pmd_compliance_fraction", None
        )

    def step(self, state: SimulationState) -> None:
        dt_years = state.dt / _SECONDS_PER_YEAR
        rng = state.rng("source_sink")
        shell_count = state.active_counts.shape[0]

        if hasattr(self.config, "launch_scenario"):
            if self.launch_projection is None:
                self.launch_projection = LaunchProjection.from_satcat(
                    PROJECT_ROOT / self.config.launch_history_path,
                    state.shell_edges_m,
                    self.config.launch_history_years,
                    self.config.launch_scenario,
                )
            launch_means = self.launch_projection.expected_launches(
                state.time / _SECONDS_PER_YEAR, dt_years
            )
        else:
            launch_means = (
                np.broadcast_to(self.launch_rates_per_year, shell_count) * dt_years
            )

        for shell, launch_mean in enumerate(launch_means):
            launch_count = int(rng.poisson(launch_mean))
            if launch_count:
                state.add_satelites_new([(("active", shell, 0, 0), launch_count)])

        state.advance_ages_satelites()
        if self.operational_lifetime_years is not None:
            self.retire_satellites(state, rng)

    def retire_satellites(self, state, rng):
        """Retire only age cells that have reached their planned service lifetime."""
        # Fixed lifetime is a scenario assumption; age precision is the histogram
        # resolution. Do not apply an age-independent hazard to every satellite.
        mature = (
            state.age_edges[:-1] >= self.operational_lifetime_years * _SECONDS_PER_YEAR
        )
        for shell, age in np.argwhere((state.active_counts > 0) & mature[None, :]):
            retired = int(state.active_counts[shell, age])
            disposed = int(rng.binomial(retired, self.pmd_compliance_fraction))
            failed = retired - disposed
            entity = ("active", int(shell), 0, 0)
            if failed:
                state.derelict_satelites_active([(entity, failed)], ages=[age])
            if disposed:
                # Direct-reentry approximation: successful PMD removes the host
                # at this step; finite burn/transit time and propellant are omitted.
                # Same sink abstraction as MOCAT: https://arxiv.org/html/2408.15025v1#S3
                state.remove_satelites([(entity, disposed)], ages=[age])
