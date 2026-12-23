import numpy as np

from tools.core.state import SimulationState

from .sampling import sample_step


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

    # DETERMINE OBJECT COLLISION RADII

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

    # SIMULATION STEP

    def step(self, state: SimulationState) -> None:
        sample_step(self, state)
