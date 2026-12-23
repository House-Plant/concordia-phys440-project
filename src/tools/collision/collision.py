import numpy as np
from numba import njit

from tools.core.state import SimulationState


class CollisionModule:
    """Sample collisions by size, retaining each participant's area-to-mass bin."""

    # 1. INITIALIZATION

    def __init__(self, module_config):
        self.config = module_config
        self.channel_cache = {}

    # 2. COLLISION CROSS-SECTION

    @staticmethod
    def collision_cross_section(r_A, r_B):
        return np.pi * (r_A + r_B) ** 2

    # 3. NUMBER OF POSSIBLE COLLISION PAIRS

    @staticmethod
    def number_of_pairs(N_A, N_B, same_population=False):
        if same_population:
            return N_A * (N_A - 1) // 2
        return N_A * N_B

    # 4. COLLISION RATE

    @staticmethod
    def collision_rate(number_pairs, sigma_AB, v_rel, V_shell):
        return number_pairs * sigma_AB * v_rel / V_shell

    # 5. IDENTIFY SIZE GROUPS WITHIN A SHELL

    @staticmethod
    def get_shell_entities(state, shell):
        """Group debris by length; the area-to-mass index is a placeholder."""
        debris_counts = state.get_debris_counts(shell).sum(axis=1)
        entities = [("active", shell, 0, 0), ("derelict", shell, 0, 0)]
        entities += [
            ("debris", shell, length_bin, 0) for length_bin in range(len(debris_counts))
        ]
        counts = np.concatenate(
            (
                [state.active_counts[shell].sum(), state.derelict_counts[shell].sum()],
                debris_counts,
            )
        )
        entities = [entity for entity, count in zip(entities, counts) if count > 0]
        return entities, counts[counts > 0]

    # 6. DETERMINE OBJECT COLLISION RADII

    @staticmethod
    def get_collision_radius(state, entity):
        population, shell, length_bin, area_mass_bin = entity
        if population in ("active", "derelict"):
            return state.satellite_properties[population]["collision_radius_m"]
        return np.sqrt(state.debris_area_m2[length_bin] / np.pi)

    # 7. IDENTIFY ENABLED COLLISION CATEGORIES

    def collision_enabled(self, entity_A, entity_B):
        order = {"active": 0, "derelict": 1, "debris": 2}
        types = sorted([entity_A[0], entity_B[0]], key=order.get)
        return getattr(self.config, "_".join(types))

    def avoidance_probability(self, type_A, type_B, r_A, r_B):
        """MOCAT size law: Jang & Linares (2024), Eq. 2, radii in metres."""
        if "active" not in (type_A, type_B):
            return 0.0
        if type_A == type_B:
            return self.config.active_active_avoidance
        radius = r_B if type_A == "active" else r_A
        return self.config.active_inactive_avoidance / (
            1 + np.exp(-25 * (radius - 0.3))
        )

    # 8. CONSTRUCT POSSIBLE COLLISION CHANNELS

    def get_collision_channels(self, state, entities, shell):
        cached = self.channel_cache.get(shell)
        if cached is not None and cached[0] == entities:
            return cached[1], cached[2]

        radii = [self.get_collision_radius(state, entity) for entity in entities]
        channels = []
        coefficients = []
        for i in range(len(entities)):
            for j in range(i, len(entities)):
                if not self.collision_enabled(entities[i], entities[j]):
                    continue
                sigma_AB = self.collision_cross_section(radii[i], radii[j])
                coefficient = self.collision_rate(
                    1,
                    sigma_AB,
                    state.relative_speed_m_s[shell],
                    state.shell_volumes_m3[shell],
                )
                coefficient *= 1 - self.avoidance_probability(
                    entities[i][0], entities[j][0], radii[i], radii[j]
                )
                channels.append((i, j))
                coefficients.append(coefficient)

        channels = np.asarray(channels, dtype=int).reshape(-1, 2)
        coefficients = np.asarray(coefficients, dtype=float)
        self.channel_cache[shell] = (entities, channels, coefficients)
        return channels, coefficients

    # 9. CALCULATE COLLISION RATES

    @staticmethod
    @njit(cache=True)
    def get_collision_rates(channels, coefficients, counts):
        i = channels[:, 0]
        j = channels[:, 1]
        a = counts[i].astype(np.float64)
        b = counts[j].astype(np.float64)
        pairs = np.where(i == j, a * (a - 1) / 2, a * b)
        return pairs * coefficients

    # 10. MONTE CARLO COLLISION SAMPLING

    def sample_shell_collisions(self, state, shell, rng):
        entities, remaining_counts = self.get_shell_entities(state, shell)
        remaining_debris = state.get_debris_counts(shell).copy()
        channels, coefficients = self.get_collision_channels(state, entities, shell)
        collisions = {}
        elapsed_time = 0.0
        # Reuse scratch arrays and the bound rate function inside the original loop.
        cumulative_rates = np.empty(len(channels))
        area_mass_cumulative = np.empty(remaining_debris.shape[1], dtype=np.int64)
        get_rates = self.get_collision_rates

        while elapsed_time < state.dt:
            rates = get_rates(channels, coefficients, remaining_counts)
            total_rate = rates.sum()
            if total_rate <= 0:
                break
            elapsed_time += rng.exponential(scale=1.0 / total_rate)
            if elapsed_time >= state.dt:
                break

            np.cumsum(rates, out=cumulative_rates)
            channel_index = np.searchsorted(
                cumulative_rates, rng.random() * total_rate, side="right"
            )
            participants = []
            for index in channels[channel_index]:
                entity = entities[index]
                if entity[0] == "debris":
                    length_bin = entity[2]
                    draw = rng.integers(remaining_counts[index])
                    np.cumsum(remaining_debris[length_bin], out=area_mass_cumulative)
                    area_mass_bin = int(
                        np.searchsorted(area_mass_cumulative, draw, side="right")
                    )
                    entity = ("debris", shell, length_bin, area_mass_bin)
                    remaining_debris[length_bin, area_mass_bin] -= 1
                participants.append(entity)
                remaining_counts[index] -= 1

            pair = tuple(sorted(participants))
            collisions[pair] = collisions.get(pair, 0) + 1

        return collisions

    # 11. SIMULATION STEP

    def step(self, state: SimulationState) -> None:
        rng = state.rng("collision")
        collisions = {}
        for shell in range(state.active_counts.shape[0]):
            collisions.update(self.sample_shell_collisions(state, shell, rng))
        state.collisions_this_step.clear()
        state.collisions_this_step.update(collisions)
