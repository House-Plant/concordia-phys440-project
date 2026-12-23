"""Data container shared by the simulation's external physics modules.

Array dimensions: S = shells, A = satellite-age bins, L = debris-length bins,
Q = debris area-to-mass bins. Histograms store integer object counts.
Parallel floating-point arrays store total mass in each cell [kg].
Initialization supplies the arrays and parameters.
"""

import warnings
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import numpy.typing as npt

from tools.core.randomness import RandomStreams

type Entity = tuple[Literal["active", "derelict", "debris"], int, int, int]


@dataclass(kw_only=True)
class SimulationState:
    """Current populations, prescribed inputs, and the collision handoff.

    External modules operate on this same object. Population totals and averages
    are derived from the histogram age distribution. Data recording, along with all
    associated model physics, happen externally in seperate modules.
    """

    # 1. Primary runtime information.
    # Authoritative evolving populations: nonnegative integer arrays.
    active_counts: np.ndarray  # [S, A]
    derelict_counts: np.ndarray  # [S, A]
    debris_counts: np.ndarray  # [S, L, Q], JOINT length / area-to-mass histogram

    active_total_mass_kg: np.ndarray | None = None  # [S, A]
    derelict_total_mass_kg: np.ndarray | None = None  # [S, A]
    debris_total_mass_kg: np.ndarray | None = None  # [S, L, Q]

    # Runtime clock (in seconds) and random stream persist between timesteps.
    time: float = 0.0
    dt: float = 0.0  # controller sets a positive duration before each cycle

    # Sampled events cannot be recovered from the population histograms alone.
    # Temporary tally: (first participant, second participant) ===> count.
    # Participants: ("active", shell, 0, 0), ("derelict", shell, 0, 0), or
    # ("debris", shell, length_bin, area_to_mass_bin). Store each unordered pair once.
    # Collision sampling writes collision tallies, and then fragmentation consumes them to update populations.
    # Clears before the next cycle.
    # the field(default_factory=dict) essentially ensures only copies of this can be assigned to variables.
    collisions_this_step: dict[tuple[Entity, Entity], int] = field(default_factory=dict)

    # 2. Primary unchanging definitions and prescribed inputs.
    # Configured time grid. Duration = count * width
    time_bin_count: int
    time_bin_width: float

    # Fixed shell geometry and prescribed relative collision speeds.
    shell_edges_m: np.ndarray  # [S + 1], increasing altitude boundaries
    relative_speed_m_s: np.ndarray  # [S], relative average collision speed in shell

    # Histogram boundaries are independent of controller-selected timesteps.
    age_edges: np.ndarray  # [A + 1], age in seconds, starting at zero
    length_edges_m: np.ndarray  # [L + 1], characteristic fragment length
    area_to_mass_edges_m2_per_kg: np.ndarray  # [Q + 1]

    # debris_drag_coefficient: float
    # Keys "active" and "derelict", each mapping to mass_kg, collision_radius_m,
    # drag_area_m2, and drag_coefficient for one representative satellite.
    satellite_properties: dict[str, dict[str, float]]
    atmospheric_density_kg_m3: np.ndarray  # [S], prescribed static profile

    # 3. Derived quantities stored for convenience.
    # Calculated from shell edges and the initializer's chosen Earth radius.
    shell_volumes_m3: np.ndarray  # [S]

    # Calculated using the initializer's representative-size/shape and
    # representative area-to-mass conventions; bin edges alone are insufficient.
    debris_area_m2: np.ndarray  # [L], representative projected area
    debris_mass_kg: np.ndarray  # [L, Q], reference mass for initialization/additions

    # 4. Module instance references
    # Module instance references for the current runtime as stored here

    # Random generator instance reference, initialized beforehand
    random_streams: RandomStreams

    # State random generator seed
    seed: int = 1

    # Collision module instance reference, initialized beforehand
    collisionModule: object

    # Fragmentation module instance reference, initialized beforehand
    fragmentationModule: object

    # Source-Sink module instance reference, initialized beforehand
    sourcesinkModule: object

    # Atmospheric drag module instance reference, initialized beforehand
    atmospherModule: object

    # Recorder module instance reference, initialized beforehand
    recorderModule: object

    # METHODS (1): Core Utility Methods
    # Below are the instance methods indicated to core utilities within the instance.

    def __post_init__(self):
        """Initialize unspecified mass totals using the reference object masses."""
        if self.active_total_mass_kg is None:
            self.active_total_mass_kg = self.active_counts * float(
                self.satellite_properties["active"]["mass_kg"]
            )
        if self.derelict_total_mass_kg is None:
            self.derelict_total_mass_kg = self.derelict_counts * float(
                self.satellite_properties["derelict"]["mass_kg"]
            )
        if self.debris_total_mass_kg is None:
            self.debris_total_mass_kg = self.debris_counts * np.asarray(
                self.debris_mass_kg, dtype=float
            )

    def rng(self, component: str) -> np.random.Generator:
        """
        An externally accessed wrapper method. This takes the component name token as a string,
        and returns it's unique persistent random number generation stream.
        """
        return self.random_streams.get(component)

    # METHODS (2): Population Getter Methods
    # Below are the instance methods indicated for getting (reading) population attributes,
    # as well as some other simulation parameters.
    # Histogram getters return read-only views of all shells or one shell, without copying counts.
    # Getters do not modify state or use random streams.
    # Invalid entity types and negative or out-of-range indices will throw errors.

    def get_entity_count(self, entity: Entity) -> int:
        """Scalar equivalent of get_entity_counts, without a temporary array."""
        population, shell, length, area_mass = entity
        if population == "debris":
            return int(self.debris_counts[shell, length, area_mass])
        if length != 0 or area_mass != 0:
            raise ValueError("Satellite physical-bin indices must be zero.")
        return int(self._satellite_population(population)[shell].sum())

    def get_entity_mean_mass(self, entity: Entity, count: int | None = None) -> float:
        """Scalar tracked mean mass, optionally using an already-read count."""
        population, shell, length, area_mass = entity
        if count is None:
            count = self.get_entity_count(entity)
        if not count:
            return 0.0
        masses = self._population_mass(population)
        mass = (
            masses[shell, length, area_mass]
            if population == "debris"
            else masses[shell].sum()
        )
        return float(mass / count)

    def remove_debris_cell(self, entity: Entity, number: int) -> float:
        """Remove a known debris batch, moving its proportional tracked mass."""
        if entity[0] != "debris":
            raise ValueError("Expected debris entity.")
        index = entity[1:]
        available = self.debris_counts[index]
        if number < 0 or number > available:
            raise ValueError("Invalid debris removal.")
        mass = (
            float(self.debris_total_mass_kg[index] * (number / available))
            if available
            else 0.0
        )
        self.debris_counts[index] -= number
        self.debris_total_mass_kg[index] -= mass
        return mass

    def add_debris_histogram(self, counts: np.ndarray) -> None:
        """Add nonnegative integer counts at the reference mass of each cell."""
        if (
            counts.shape != self.debris_counts.shape
            or not np.issubdtype(counts.dtype, np.integer)
            or np.any(counts < 0)
        ):
            raise ValueError("Invalid debris additions histogram.")
        self.debris_counts += counts
        self.debris_total_mass_kg += counts * self.debris_mass_kg

    def get_entity_counts(self, entities: Sequence[Entity]):
        """
        Code to get number of entities of given types
        Satellites (active or derelict) return total count across ages in their shell
        Debris entities return count in their specified shell, length, and area-to-mass bin
        Returns integer array [N] in the same order as the supplied entity references
        NOTE: Satellite entity references must use zero for both physical-bin indices
        """
        counts = np.zeros(len(entities), dtype=int)

        for index in range(len(entities)):
            entity = entities[index]
            population = entity[0]
            shell = entity[1]
            length_bin = entity[2]
            area_to_mass_bin = entity[3]

            if population == "active" or population == "derelict":
                if length_bin != 0 or area_to_mass_bin != 0:
                    raise ValueError("Satellite physical-bin indices must be zero.")
                age_counts = self.get_satellite_age_counts(population, shell)
                counts[index] = age_counts.sum()
            elif population == "debris":
                debris_counts = self.get_debris_counts(shell)
                self._check_index(length_bin, debris_counts.shape[0])
                self._check_index(area_to_mass_bin, debris_counts.shape[1])
                counts[index] = debris_counts[length_bin, area_to_mass_bin]
            else:
                raise ValueError("Unknown population type.")

        return counts

    def get_entity_total_mass_kg(self, entities: Sequence[Entity]):
        """Return total mass per entity, summing satellite masses over ages."""
        masses = np.zeros(len(entities), dtype=float)
        for index, (population, shell, length_bin, area_mass_bin) in enumerate(
            entities
        ):
            totals = self._population_mass(population)
            if population == "debris":
                masses[index] = totals[shell, length_bin, area_mass_bin]
            else:
                masses[index] = totals[shell].sum()
        return masses

    def get_entity_mean_mass_kg(self, entities: Sequence[Entity]):
        """Return mean object mass per entity, or zero for an empty entity."""
        counts = self.get_entity_counts(entities)
        masses = self.get_entity_total_mass_kg(entities)
        return np.divide(masses, counts, out=np.zeros_like(masses), where=counts > 0)

    def get_satellite_age_counts(
        self,
        population: Literal["active", "derelict"],
        shell: int | None = None,
    ):
        """
        Code to get satellite age histogram counts for active or derelict population
        Shell selection is optional. In the absence, returns a read-only view [S, A] of all shells
        Passing one shell index returns a read-only view [A] of that shell's age counts
        Uses basic indexing so population data is shared without copying or reconstruction
        NOTE: NOT FOR DEBRIS POPULATION, WILL THROW ERROR IF USED
        """
        counts = self._satellite_population(population)

        if shell is None:
            view = counts.view()
        else:
            self._check_index(shell, counts.shape[0])
            view = counts[shell]

        # This magic flag makes a read-only image without copying the array completely.
        # This saves massive compute for small timesteps, while also enforcing
        # read-only permissions so there are no "forgot to write .copy()" shenanigans afoot
        view.flags.writeable = False
        return view

    def get_debris_counts(self, shell: int | None = None):
        """
        Code to get joint debris histogram counts for all altitude shells or one shell
        Shell is optional. In the absence, returns a read-only view [S, L, Q] of all shells
        Passing one shell index returns a read-only view [L, Q] of that shell's debris counts
        """
        if shell is None:
            view = self.debris_counts.view()
        else:
            self._check_index(shell, self.debris_counts.shape[0])
            view = self.debris_counts[shell]

        # See comment above
        view.flags.writeable = False
        return view

    def get_collisions_this_step(self):
        """
        Code to get the existing sparse collision tally dictionary for the current timestep
        Maps (first_entity, second_entity) to integer event count
        Empty mapping indicates no recorded collisions
        """
        return self.collisions_this_step

    # METHODS (3): Population Setter Methods
    # Below are the instance methods indicated for setting (modifying) population attributes
    # Implicitly, all methods below will refuse setting negative population numbers under any circumstance,
    # and will throw a runtime warning if such a modification is requested.

    def remove_entities(
        self, entities: Sequence[tuple[Entity, int]], random_generator=None
    ):
        """
        Code to remove number of entities of given types
        Satelites (active or derelict) are removed randomly from age distribution
        NOTE: Recommend using dedicated remove_satelites method for launches and transfer_entities_shell for transfers
        If this is used for satelites, requires passing your random_generator stream
        Removes each cell's mean mass per object and returns removed masses [kg].
        """
        removed_masses = np.zeros(len(entities), dtype=float)
        for index, entry in enumerate(entities):
            entity = entry[0]
            number = entry[1]
            population = entity[0]
            shell = entity[1]
            length_bin = entity[2]
            area_to_mass_bin = entity[3]

            if population == "debris":
                available = self.debris_counts[shell, length_bin, area_to_mass_bin]
                if self._can_change_population(number, available):
                    mass = self._selected_mass(
                        available,
                        self.debris_total_mass_kg[shell, length_bin, area_to_mass_bin],
                        number,
                    )
                    self.debris_counts[shell, length_bin, area_to_mass_bin] -= number
                    self.debris_total_mass_kg[shell, length_bin, area_to_mass_bin] -= (
                        mass
                    )
                    removed_masses[index] = mass
            else:
                removed_masses[index] = self.remove_satelites(
                    [(entity, number)], random_generator=random_generator
                )[0]
        return removed_masses

    def add_entities(
        self,
        entities: Sequence[tuple[Entity, int]],
        random_generator=None,
        *,
        total_masses_kg: Sequence[float] | None = None,
    ):
        """
        Code to add number of entities of given types
        Satelites (active or derelict) are added to youngest age bin (as if they were launched)
        NOTE: Recommend using dedicated add_satelites_new method for launches and transfer_entities_shell for transfers
        If this is used for satelites, requires passing your random_generator stream
        total_masses_kg supplies one batch mass per entry; omitted masses use
        the reference object masses. A zero-count entry must have zero mass.
        """
        for index, entry in enumerate(entities):
            entity = entry[0]
            number = entry[1]
            population = entity[0]
            shell = entity[1]
            length_bin = entity[2]
            area_to_mass_bin = entity[3]

            if not self._can_change_population(number):
                continue

            if population == "debris":
                mass = (
                    number * self.debris_mass_kg[length_bin, area_to_mass_bin]
                    if total_masses_kg is None
                    else total_masses_kg[index]
                )
                self.debris_counts[shell, length_bin, area_to_mass_bin] += number
                self.debris_total_mass_kg[shell, length_bin, area_to_mass_bin] += mass
            else:
                counts = self._satellite_population(population)
                if random_generator is None:
                    raise ValueError("Satellite additions require a random generator.")
                mass = (
                    number * self.satellite_properties[population]["mass_kg"]
                    if total_masses_kg is None
                    else total_masses_kg[index]
                )
                counts[shell, 0] += number
                self._population_mass(population)[shell, 0] += mass

    def transfer_entities_shell(
        self,
        entities: Sequence[tuple[Entity, int]],
        new_altitude_shells: npt.ArrayLike,
        ages: Sequence[int] | None = None,
        random_generator=None,
    ):
        """
        Code to transfer number of entities to new altitude shells
        Satelites (active or derelict) are sampled randomly from local
        age distribution and keep their age on transfer
        If this is used for satelites, requires passing your random_generator stream
        Supports optional passing of age argument, if age specific transfers are required.
        """
        for index in range(len(entities)):
            entry = entities[index]
            entity = entry[0]
            number = entry[1]
            population = entity[0]
            shell = entity[1]
            length_bin = entity[2]
            area_to_mass_bin = entity[3]
            new_shell = new_altitude_shells[index]

            if population == "debris":
                counts = self.debris_counts
                available = counts[shell, length_bin, area_to_mass_bin]
                if self._can_change_population(number, available):
                    masses = self.debris_total_mass_kg
                    mass = self._selected_mass(
                        available, masses[shell, length_bin, area_to_mass_bin], number
                    )
                    counts[shell, length_bin, area_to_mass_bin] -= number
                    counts[new_shell, length_bin, area_to_mass_bin] += number
                    masses[shell, length_bin, area_to_mass_bin] -= mass
                    masses[new_shell, length_bin, area_to_mass_bin] += mass
            else:
                counts = self._satellite_population(population)
                age = None
                if ages is not None:
                    age = ages[index]

                selected = self._select_satellite_ages(
                    counts[shell], number, age, random_generator
                )
                if selected is not None:
                    masses = self._population_mass(population)
                    mass = self._selected_mass(counts[shell], masses[shell], selected)
                    counts[shell] -= selected
                    counts[new_shell] += selected
                    masses[shell] -= mass
                    masses[new_shell] += mass

    def derelict_satelites_active(
        self,
        entities: Sequence[tuple[Entity, int]],
        ages: Sequence[int] | None = None,
        random_generator=None,
    ):
        """
        Code to transition a number of satelites (active only) of various ages to derelicts
        Ages is optional. In the absence, satelites will be picked from local age distribution
        New derelicts inherit the age of the satelite they were born from
        NOTE: NOT FOR DERELICT OR DEBRIS ENTITIES, WILL THROW ERROR IF USED
        If this is used without ages, requires passing your random_generator stream
        """
        for index in range(len(entities)):
            entry = entities[index]
            entity = entry[0]
            number = entry[1]
            population = entity[0]
            shell = entity[1]
            if population != "active":
                raise ValueError("Only active satellites can become derelicts.")

            age = None
            if ages is not None:
                age = ages[index]

            selected = self._select_satellite_ages(
                self.active_counts[shell], number, age, random_generator
            )
            if selected is not None:
                mass = self._selected_mass(
                    self.active_counts[shell],
                    self.active_total_mass_kg[shell],
                    selected,
                )
                self.active_counts[shell] -= selected
                self.derelict_counts[shell] += selected
                self.active_total_mass_kg[shell] -= mass
                self.derelict_total_mass_kg[shell] += mass

    def remove_satelites(
        self,
        entities: Sequence[tuple[Entity, int]],
        ages: Sequence[int] | None = None,
        random_generator=None,
    ):
        """
        Code to remove number of satelites (active or derelict) of various ages
        Ages is optional. In the absence, satelites will be picked from local age distribution
        NOTE: NOT FOR DEBRIS ENTITIES, WILL THROW ERROR IF USED
        If this is used without ages, requires passing your random_generator stream
        Returns one removed mass [kg] per entry, using each selected age cell's mean.
        """
        removed_masses = np.zeros(len(entities), dtype=float)
        for index in range(len(entities)):
            entry = entities[index]
            entity = entry[0]
            number = entry[1]
            population = entity[0]
            shell = entity[1]
            counts = self._satellite_population(population)

            age = None
            if ages is not None:
                age = ages[index]

            selected = self._select_satellite_ages(
                counts[shell], number, age, random_generator
            )
            if selected is not None:
                masses = self._population_mass(population)
                mass = self._selected_mass(counts[shell], masses[shell], selected)
                counts[shell] -= selected
                masses[shell] -= mass
                removed_masses[index] = mass.sum()
        return removed_masses

    def add_satelites_new(self, satelite_nums: Sequence[tuple[Entity, int]]):
        """
        Code to add satelites to first age bin
        NOTE: NOT FOR DERELICT OR DEBRIS ENTITIES, WILL THROW ERROR IF USED
        """
        for entry in satelite_nums:
            entity = entry[0]
            number = entry[1]
            population = entity[0]
            shell = entity[1]
            if population != "active":
                raise ValueError("New satellites must belong to the active population.")

            if self._can_change_population(number):
                self.active_counts[shell, 0] += number
                self.active_total_mass_kg[shell, 0] += (
                    number * self.satellite_properties["active"]["mass_kg"]
                )

    def advance_ages_satelites(self):
        """
        Code that checks if n != 0, where
        n = np.floor( ((time % time_bin_width) + dt)/time_bin_width )
        If this is true, it shifts (advances) satelite age histogram counts by n bins
        """
        elapsed = (self.time % self.time_bin_width) + self.dt
        intervals = int(np.floor(elapsed / self.time_bin_width))
        if intervals == 0:
            return

        # Run for every age bin in both active and derelict satelites
        satellite_populations = [
            self.active_counts,
            self.derelict_counts,
            self.active_total_mass_kg,
            self.derelict_total_mass_kg,
        ]
        for counts in satellite_populations:
            oldest_age_bin = counts.shape[1] - 1
            age_bin = oldest_age_bin - 1

            while age_bin >= 0:
                new_age_bin = age_bin + intervals
                if new_age_bin > oldest_age_bin:
                    new_age_bin = oldest_age_bin

                counts[:, new_age_bin] += counts[:, age_bin]
                counts[:, age_bin] = 0
                age_bin -= 1

    def _population_mass(self, population):
        return getattr(self, f"{population}_total_mass_kg")

    @staticmethod
    def _selected_mass(counts, masses, selected):
        """Take the selected fraction of each cell's mass, including empty cells."""
        fraction = np.divide(
            selected, counts, out=np.zeros_like(counts, dtype=float), where=counts > 0
        )
        return fraction * masses

    def _satellite_population(self, population):
        if population == "active":
            return self.active_counts
        if population == "derelict":
            return self.derelict_counts
        raise ValueError("Population must be active or derelict satellites.")

    def _check_index(self, index, size):
        if index < 0 or index >= size:
            raise IndexError("Population index is out of range.")

    def _can_change_population(self, number, available=None):
        if number < 0:
            warnings.warn("Population counts cannot be negative.", RuntimeWarning)
            return False
        if available is not None and number > available:
            warnings.warn("Not enough entities are available.", RuntimeWarning)
            return False
        return True

    def _select_satellite_ages(self, counts, number, age, random_generator):
        if age is None:
            available = counts.sum()
        else:
            available = counts[age]

        if not self._can_change_population(number, available):
            return None

        if age is None:
            if random_generator is None:
                raise ValueError("Satellite selection requires a random generator.")
            return random_generator.multivariate_hypergeometric(counts, number)

        selected = np.zeros_like(counts)
        selected[age] = number
        return selected
