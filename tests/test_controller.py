from types import SimpleNamespace

import numpy as np
import pytest
from scipy.stats import gamma

from tools.core.controller import controller


@pytest.fixture
def make_controller(monkeypatch):
    def make(**settings):
        config = SimpleNamespace(
            dt=10.0,
            dt_min=0.0,
            dt_max=1000.0,
            n=10,
            alpha=0.5,
            collision_window_seconds=settings.pop("collision_window_seconds", 30000.0),
            **settings,
        )
        module = SimpleNamespace(step=lambda state: None)
        state = SimpleNamespace(
            time=0.0,
            active_counts=np.zeros((2, 1), dtype=int),
            collisions_this_step={},
            recorderModule=module,
            collisionModule=module,
            atmospherModule=module,
            fragmentationModule=module,
            sourcesinkModule=module,
        )

        def build_state(self, *args, **kwargs):
            self.config = config
            return state

        monkeypatch.setattr(controller, "_build_state", build_state)
        return controller()

    return make


def complete_step(simulation, duration, counts=(0, 0)):
    simulation.state.dt = duration
    simulation.state.time += duration
    simulation.state.collisions_this_step.clear()
    for shell, count in enumerate(counts):
        if count:
            pair = (("active", shell, 0, 0), ("derelict", shell, 0, 0))
            simulation.state.collisions_this_step[pair] = count
    return simulation._dt_calculate()


@pytest.mark.parametrize("step_method", ["step", "step_debug"])
def test_collision_free_steps_recover_to_maximum(make_controller, step_method):
    simulation = make_controller()
    assert simulation.collision_window_seconds == 30 * simulation.config.dt_max
    durations = []
    for _ in range(600):
        getattr(simulation, step_method)()
        durations.append(simulation.state.dt)

    # No minimum timestep masks a collapse: collision-free evidence must recover.
    assert min(durations) > 0.49
    assert durations[-1] == simulation.config.dt_max
    assert simulation.state.time > simulation.collision_window_seconds


def test_window_expires_by_simulated_time_and_uses_previous_counts(make_controller):
    simulation = make_controller(collision_window_seconds=50.0)
    complete_step(simulation, 60.0, (7, 0))
    complete_step(simulation, 10.0, (0, 3))
    dt = complete_step(simulation, 40.0)

    # At t=110, the step ending at t=60 expires; the two newer steps span 50 s.
    np.testing.assert_array_equal(simulation.collision_counts_in_window, [0, 3])
    assert len(simulation.collision_history) == 2
    assert dt == pytest.approx(simulation.mu_limit * 50 / gamma.ppf(0.95, a=4))

    # Reading again at the same simulation time must not count the last step twice.
    assert simulation._dt_calculate() == dt
    np.testing.assert_array_equal(simulation.collision_counts_in_window, [0, 3])


def test_window_keeps_boundary_step_counts_and_full_exposure(make_controller):
    simulation = make_controller(collision_window_seconds=50.0)
    complete_step(simulation, 60.0, (7, 0))
    dt = complete_step(simulation, 10.0, (0, 3))

    # The oldest step overlaps the cutoff at t=20; retain all events and its time.
    np.testing.assert_array_equal(simulation.collision_counts_in_window, [7, 3])
    assert dt == pytest.approx(simulation.mu_limit * 70 / gamma.ppf(0.95, a=8))


def test_short_steps_do_not_erase_collision_free_exposure(make_controller):
    simulation = make_controller(collision_window_seconds=50.0)
    complete_step(simulation, 1.0, (2, 0))
    for _ in range(100):
        complete_step(simulation, 0.1)

    assert len(simulation.collision_history) == 101
    np.testing.assert_array_equal(simulation.collision_counts_in_window, [2, 0])
    expected = simulation.mu_limit * simulation.state.time / gamma.ppf(0.95, a=3)
    assert simulation._dt_calculate() == pytest.approx(expected)


def test_minimum_timestep_is_preserved(make_controller):
    simulation = make_controller(collision_window_seconds=50.0)
    simulation.config.dt_min = 0.5
    assert complete_step(simulation, 1.0, (1000, 0)) == 0.5


@pytest.mark.parametrize("window", [0, -1, float("inf"), float("nan")])
def test_window_must_be_finite_and_positive(make_controller, window):
    with pytest.raises(ValueError, match="collision_window_seconds"):
        make_controller(collision_window_seconds=window)
