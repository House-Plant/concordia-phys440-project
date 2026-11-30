
from tools.core.controller import controller
from tools.core.unit_test import dummy_config
from tools.collision.config import default_config as collision_config

# 1. Initialize simulation
simulation = controller(
    dummy_config.__file__,
    overload_collision_config_path=collision_config.__file__
)

# 2. Define test parameters
N_steps = 1000
total_collisions = 0

# 3. Display initial populations
print("\nInitial populations:")
print("Active satellites:", simulation.state.active_counts.sum())
print("Derelict satellites:", simulation.state.derelict_counts.sum())
print("Debris:", simulation.state.debris_counts.sum())

# 4. Execute simulation
for i in range(N_steps):

    simulation.step()

    # Number of collisions during current timestep
    N_collisions = sum(
        simulation.state.collisions_this_step.values()
    )

    # Cumulative number of collisions
    total_collisions += N_collisions

    # Display progress every 100 timesteps
    if (i + 1) % 100 == 0:
        print(
            f"Step {i + 1}/{N_steps} | "
            f"Total collisions: {total_collisions}",
            flush=True
        )

# 5. Display final results
print("\nSimulation completed successfully!")
print("Simulated time (s):", simulation.state.time)
print("Total collisions:", total_collisions)
