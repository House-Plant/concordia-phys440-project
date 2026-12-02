"""Payload traffic scenarios; see reports/environment_inputs.md for assumptions."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


def historical_launch_rates(path, shell_edges_m, years):
    """Annual payload counts by current/last mean altitude, including decays.

    SATCAT records launches of payload objects, not launch-vehicle flights.
    Retaining decayed payloads avoids conditioning the rate on survival.
    """
    data = pd.read_csv(path, parse_dates=["LAUNCH_DATE"])
    data = data.loc[
        data.OBJECT_TYPE.eq("PAY")
        & data.ORBIT_CENTER.eq("EA")
        & data.LAUNCH_DATE.dt.year.isin(years)
    ]
    altitude = (data.APOGEE + data.PERIGEE) * 500
    return np.array(
        [
            np.histogram(
                altitude[data.LAUNCH_DATE.dt.year.eq(year)], bins=shell_edges_m
            )[0]
            for year in years
        ],
        dtype=float,
    )


@dataclass
class LaunchProjection:
    """Integrate constant, linear, or saturating logistic payload traffic.

    The last complete historical year fixes the initial rate and shell weights.
    The first and last years fix the nonnegative initial annual slope. Logistic
    caps (2x and 4x) are sensitivity assumptions, not published forecasts.
    """

    annual_shell_rates: np.ndarray
    fractional_slope: float
    scenario: str = "constant"

    @classmethod
    def from_satcat(cls, path, shell_edges_m, years, scenario):
        rates = historical_launch_rates(path, shell_edges_m, years)
        slope = max(0.0, (rates[-1].sum() - rates[0].sum()) / (years[-1] - years[0]))
        return cls(rates[-1], slope / rates[-1].sum(), scenario)

    def expected_launches(self, start_year, duration_years):
        """Poisson means per shell, integrated over the entire timestep."""
        end_year = start_year + duration_years
        if self.scenario == "none":
            exposure = 0.0
        elif self.scenario == "constant" or self.fractional_slope == 0:
            exposure = duration_years
        elif self.scenario == "linear":
            exposure = duration_years * (
                1 + self.fractional_slope * (start_year + end_year) / 2
            )
        else:
            cap = {"moderate": 2.0, "high": 4.0}[self.scenario]
            growth = self.fractional_slope / (1 - 1 / cap)
            offset = np.log(cap - 1)
            exposure = (
                cap
                / growth
                * (
                    np.logaddexp(growth * end_year, offset)
                    - np.logaddexp(growth * start_year, offset)
                )
            )
        return self.annual_shell_rates * exposure
