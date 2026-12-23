"""Default binomial shell transport with simultaneous array transfers.

Circular-orbit decay basis: D'Ambrosio, Lifson & Linares (2022), Eq. 14,
https://arxiv.org/html/2206.05345v1 . The inherited probability is
p = 1-exp(-|dh/dt|*dt/width). Both implementations permit only ONE shell crossing
per step: the mean flux is width*p/dt, below |dh/dt| when dt is large. Vectorizing
does not fix this time discretization, add solar variability, redistribute
eccentric fragments, or supply active station-keeping. Density is evaluated at
shell centres and A/M uses reference masses even after tracked crater erosion,
matching the default; these are physical closure limitations, not speed gains.
The configured density normalization/exponent have no provenance cited in the
core default file; the reference above supports the decay equation, not an
empirical validation of those density inputs or their 200--2,000 km coverage.
"""

import numpy as np


class AtmosphereModule:
    def __init__(self, module_config):
        self.config = module_config

        self.mu = float(module_config.earth_mu_m3_s2)
        self.earth_radius = float(module_config.earth_radius_m)
        self.debris_cd = float(module_config.debris_drag_coefficient)

        self.removed_this_step = 0

        if not all(
            np.isfinite(x) and x > 0
            for x in (self.mu, self.earth_radius, self.debris_cd)
        ):
            raise ValueError("Atmosphere parameters must be finite and positive.")

    def decay_rate(self, altitude, density, area_to_mass, cd):
        """Calculate altitude loss in metres per second."""

        return (
            -cd
            * area_to_mass
            * density
            * np.sqrt(self.mu * (self.earth_radius + altitude))
        )

    def transition_probability(self, altitude, density, area_to_mass, cd, width, dt):
        """Calculate the probability of moving down one shell."""

        rate = self.decay_rate(altitude, density, area_to_mass, cd)

        return -np.expm1(-np.abs(rate) * dt / width)

    def step(self, state):
        dt = state.dt
        widths = np.diff(state.shell_edges_m)
        centers = (state.shell_edges_m[1:] + state.shell_edges_m[:-1]) / 2
        density = state.atmospheric_density_kg_m3
        if (
            not np.isfinite(dt)
            or dt < 0
            or np.any(widths <= 0)
            or not np.all(np.isfinite(widths))
            or np.any(density < 0)
            or not np.all(np.isfinite(density))
        ):
            raise ValueError("Invalid timestep, shell widths, or atmospheric density.")
        rng = state.rng("atmosphere")
        self.removed_this_step = 0
        for population in ("active", "derelict", "debris"):
            counts = getattr(state, population + "_counts")
            masses = getattr(state, population + "_total_mass_kg")
            if population == "debris":
                ratio = state.debris_area_m2[:, None] / state.debris_mass_kg
                p = self.transition_probability(
                    centers[:, None, None],
                    density[:, None, None],
                    ratio[None],
                    self.debris_cd,
                    widths[:, None, None],
                    dt,
                )
            else:
                props = state.satellite_properties[population]
                ratio = props["drag_area_m2"] / props["mass_kg"]
                p = self.transition_probability(
                    centers, density, ratio, props["drag_coefficient"], widths, dt
                )[:, None]
            leaving = rng.binomial(counts, p)
            fraction = np.divide(
                leaving, counts, out=np.zeros_like(masses), where=counts > 0
            )
            moved_mass = masses * fraction
            # Sample from pre-transfer counts: arrivals cannot move again in this
            # step. Same draws as the default, with only summation-order roundoff
            # in proportional mass transfers; no additional transport model.
            counts -= leaving
            masses -= moved_mass
            counts[:-1] += leaving[1:]
            masses[:-1] += moved_mass[1:]
            self.removed_this_step += int(leaving[0].sum())
