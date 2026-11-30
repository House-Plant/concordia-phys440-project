"""Personal test script for the source-sink module and full simulation."""

import copy
from types import SimpleNamespace

from tools.core.controller import controller
from tools.core.randomness import RandomStreams
from tools.sourcesink.sourcesink import SourceSinkModule
from tools.test_tools import plot_simulation_progress

SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


def make_test_state(original_state, seed):
    """Make an independent state copy so the checks don't alter the full run."""
    test_state = copy.copy(original_state)
    test_state.active_counts = original_state.active_counts.copy()
    test_state.derelict_counts = original_state.derelict_counts.copy()
    test_state.debris_counts = original_state.debris_counts.copy()
    test_state.random_streams = RandomStreams(seed)
    test_state.time = 0.0
    test_state.dt = SECONDS_PER_YEAR
    return test_state


def test_source_sink(simulation_state):
    """Check launches, failed PMD, and successful PMD independently."""

    # TEST 1: Launches should increase the active satellite population.
    launch_state = make_test_state(simulation_state, seed=101)
    active_before = int(launch_state.active_counts.sum())
    derelict_before = int(launch_state.derelict_counts.sum())

    launch_config = SimpleNamespace(
        launch_rates_per_year=1000.0,
        mean_operational_lifetime_years=None,
        pmd_compliance_fraction=None,
    )
    SourceSinkModule(launch_config).step(launch_state)

    assert int(launch_state.active_counts.sum()) > active_before
    assert int(launch_state.derelict_counts.sum()) == derelict_before
    print("PASS: launches increase the active population.")

    # Use an extremely short lifetime so essentially every active satellite
    # retires during this one-year test step.
    retirement_lifetime_years = 1e-12

    # TEST 2: Failed PMD should move retired satellites into the derelict pool.
    failed_pmd_state = make_test_state(simulation_state, seed=102)
    active_before = int(failed_pmd_state.active_counts.sum())
    derelict_before = int(failed_pmd_state.derelict_counts.sum())
    assert active_before > 0, "The initial state needs active satellites for this test."

    failed_pmd_config = SimpleNamespace(
        launch_rates_per_year=0.0,
        mean_operational_lifetime_years=retirement_lifetime_years,
        pmd_compliance_fraction=0.0,
    )
    SourceSinkModule(failed_pmd_config).step(failed_pmd_state)

    assert int(failed_pmd_state.active_counts.sum()) == 0
    assert int(failed_pmd_state.derelict_counts.sum()) == derelict_before + active_before
    print("PASS: failed PMD transfers retired satellites to the derelict population.")

    # TEST 3: Successful PMD should remove retired satellites from the model.
    successful_pmd_state = make_test_state(simulation_state, seed=103)
    active_before = int(successful_pmd_state.active_counts.sum())
    derelict_before = int(successful_pmd_state.derelict_counts.sum())

    successful_pmd_config = SimpleNamespace(
        launch_rates_per_year=0.0,
        mean_operational_lifetime_years=retirement_lifetime_years,
        pmd_compliance_fraction=1.0,
    )
    SourceSinkModule(successful_pmd_config).step(successful_pmd_state)

    assert int(successful_pmd_state.active_counts.sum()) == 0
    assert int(successful_pmd_state.derelict_counts.sum()) == derelict_before
    print("PASS: successful PMD removes retired satellites.")


# Build the full simulation using the project's existing configurations.
simulation = controller(
    "src/tools/core/unit_test/dummy_config.py",
    overload_sourcesink_config_path="src/tools/sourcesink/config/default_config.py",
    overload_recorder_config_path="src/tools/recorder/config/default_config.py",
)

# Run isolated source-sink checks on copies of the initial state.
# The full simulation's own state remains unchanged.
test_source_sink(simulation.state)

# Run and plot the original full simulation.
state = simulation.run_debug(6.307e9, report_time=5)
print(state.active_counts)
plot_simulation_progress(simulation.recorder)
print("Simulation complete.")
