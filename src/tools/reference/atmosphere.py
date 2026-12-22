
"""Stochastic atmospheric decay for the orbital shell model."""

import numpy as np
from tools.core.state import SimulationState



class AtmosphereModule:

    def __init__(self, module_config):
        self.config = module_config

        self.mu = float(module_config.earth_mu_m3_s2)
        self.earth_radius = float(module_config.earth_radius_m)
        self.debris_cd = float(module_config.debris_drag_coefficient)

        self.removed_this_step = 0

        if not all(
            np.isfinite(x) and x > 0
            for x in (self.mu, self.earth_radius, self.debris_cd)):
            raise ValueError(
                "Atmosphere parameters must be finite and positive.")

    def decay_rate(self, altitude, density, area_to_mass, cd):
        """Calculate altitude loss in metres per second."""

        return -cd * area_to_mass * density * np.sqrt(
            self.mu * (self.earth_radius + altitude))

    def transition_probability(
        self, altitude, density, area_to_mass, cd, width, dt):
        """Calculate the probability of moving down one shell."""

        rate = self.decay_rate(altitude, density, area_to_mass, cd)

        return -np.expm1(-np.abs(rate) * dt / width)

    def step(self, state: SimulationState) -> None:

        dt = state.dt
        edges = state.shell_edges_m
        widths = np.diff(edges)
        centers = (edges[1:] + edges[:-1]) / 2
        density = state.atmospheric_density_kg_m3

        if (
            not np.isfinite(dt)
            or dt < 0
            or not np.all(np.isfinite(widths))
            or np.any(widths <= 0)
            or not np.all(np.isfinite(density))
            or np.any(density < 0)):
            raise ValueError(
                "Invalid timestep, shell widths, or atmospheric density.")

        rng = state.rng("atmosphere")
        self.removed_this_step = 0

        # Sample transfers before updating the populations.
        moves = []

        # Active and derelict satellites.
        for population in ("active", "derelict"):

            props = state.satellite_properties[population]

            ratio = props["drag_area_m2"] / props["mass_kg"]

            p = self.transition_probability(centers, density,ratio,props["drag_coefficient"],widths,dt)

            counts = state.get_satellite_age_counts(population)

            leaving = rng.binomial(counts, p[:, None])

            moves.append((population, leaving))

        # Debris populations.
        ratio = state.debris_area_m2[:, None] / state.debris_mass_kg

        p = self.transition_probability(centers[:, None, None],density[:, None, None],ratio[None, :, :],
            self.debris_cd,
            widths[:, None, None],
            dt)

        leaving = rng.binomial(state.get_debris_counts(), p)

        moves.append(("debris", leaving))

        # Update populations, starting from the lowest shell.
        for population, leaving in moves:

            for index in np.argwhere(leaving > 0):

                shell = int(index[0])
                number = int(leaving[tuple(index)])

                if population == "debris":

                    entity = (
                        population,
                        shell,
                        int(index[1]),
                        int(index[2]))

                    if shell == 0:
                        state.remove_entities(
                            [(entity, number)])

                    else:
                        state.transfer_entities_shell(
                            [(entity, number)],
                            [shell - 1])

                else:

                    entity = (population, shell, 0, 0)
                    age = int(index[1])

                    if shell == 0:
                        state.remove_satelites(
                            [(entity, number)],
                            ages=[age])

                    else:
                        state.transfer_entities_shell(
                            [(entity, number)],
                            [shell - 1],
                            ages=[age])

                # Count objects removed through the lower boundary.
                if shell == 0:
                    self.removed_this_step += number
