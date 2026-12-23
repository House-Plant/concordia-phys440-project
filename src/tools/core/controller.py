from collections import deque
from importlib import import_module
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.stats import gamma

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class controller:
    """
    Controller class responsible for executing the main simulation loop
    """

    def __init__(
        self,
        config_file_path: str | None = None,
        seed: int | None = None,
        overload_recorder_config_path: str | None = None,
        overload_collision_config_path: str | None = None,
        overload_atmosphere_config_path: str | None = None,
        overload_fragmentation_config_path: str | None = None,
        overload_sourcesink_config_path: str | None = None,
    ):
        # Build the state through the config specified initializer
        # Dalls back on default initializer (tools.core.initializer) if none is specified in config
        # Falls back to default config file (tools.core.config.default_config) if none is provided
        self.config = None
        self.State = None

        overload_module_paths = {
            "rcp": overload_recorder_config_path,
            "ccp": overload_collision_config_path,
            "acp": overload_atmosphere_config_path,
            "fgp": overload_fragmentation_config_path,
            "scp": overload_sourcesink_config_path,
        }

        state = self._build_state(
            config_file_path, seed=seed, overload_module_paths=overload_module_paths
        )
        self.state = state

        # Store persistent module instance references for later step calling
        self.recorder = state.recorderModule
        self.collision = state.collisionModule
        self.atmosphere = state.atmospherModule
        self.fragmentation = state.fragmentationModule
        self.sourcesink = state.sourcesinkModule

        # Initialization info for the dynamic timestep calculator
        self.mu_limit = gamma.ppf(self.config.alpha, a=self.config.n + 1)
        self.collision_window_seconds = self.config.collision_window_seconds
        if (
            not np.isfinite(self.collision_window_seconds)
            or self.collision_window_seconds <= 0
        ):
            raise ValueError("collision_window_seconds must be finite and positive")
        self.collision_history = deque()
        self.collision_counts_in_window = np.zeros(len(state.active_counts), dtype=int)
        self.last_recorded_time = state.time

    def run(self, duration_seconds):
        """Run to an absolute simulation time in seconds."""
        while self.state.time < duration_seconds:
            self.step(time_remaining=duration_seconds - self.state.time)
        if hasattr(self.recorder, "finish"):
            self.recorder.finish(self.state)
        return self.state

    def module_swap(
        self,
        overload_recorder_config_path=None,
        overload_collision_config_path=None,
        overload_atmosphere_config_path=None,
        overload_fragmentation_config_path=None,
        overload_sourcesink_config_path=None,
        overload_launch_config_path=None,
    ):
        """Replace selected modules without resetting the simulation state.

        overload_launch_config_path is an alias for the source/sink config.
        """
        replacements = (
            (
                "recorder",
                "recorderModule",
                "RecorderModule",
                overload_recorder_config_path,
            ),
            (
                "collision",
                "collisionModule",
                "CollisionModule",
                overload_collision_config_path,
            ),
            (
                "atmosphere",
                "atmospherModule",
                "AtmosphereModule",
                overload_atmosphere_config_path,
            ),
            (
                "fragmentation",
                "fragmentationModule",
                "FragmentationModule",
                overload_fragmentation_config_path,
            ),
            (
                "sourcesink",
                "sourcesinkModule",
                "SourceSinkModule",
                overload_sourcesink_config_path or overload_launch_config_path,
            ),
        )
        for name, state_name, class_name, path in replacements:
            if path is not None:
                config = self._load_module(path)
                module = getattr(import_module(config.module_name), class_name)(config)
                setattr(self, name, module)
                setattr(self.state, state_name, module)

    def step(self, time_remaining: float = float("inf")):
        dt = self._dt_calculate()
        if time_remaining < dt:
            dt = time_remaining
        self.state.dt = dt
        self.sourcesink.step(self.state)
        self.collision.step(self.state)
        self.fragmentation.step(self.state)
        self.atmosphere.step(self.state)
        self.state.time += dt
        self.recorder.step(self.state)

        return self.state

    def step_debug(self, time_remaining: float = float("inf")):
        """Run one step and return each module's elapsed runtime in seconds."""
        dt = self._dt_calculate()
        if time_remaining < dt:
            dt = time_remaining
        self.state.dt = dt
        runtimes = {}
        for name in (
            "sourcesink",
            "collision",
            "fragmentation",
            "atmosphere",
            "recorder",
        ):
            if name == "recorder":
                self.state.time += dt
            module = getattr(self, name)
            start = perf_counter()
            module.step(self.state)
            runtimes[name] = perf_counter() - start
        return runtimes

    def run_debug(self, duration_seconds, report_time: float = 5.0):
        """Run to the target simulation time, reporting averages since each report.

        Check real-time report boundaries after every step, measured from run start.
        """
        if not np.isfinite(report_time) or report_time <= 0:
            raise ValueError("report_time must be a finite positive number of seconds")

        run_start = perf_counter()
        simulation_start = self.state.time
        last_report_period = 0
        module_totals = {}
        steps = 0
        real_time_total = simulation_time_total = collision_total = 0.0

        while self.state.time < duration_seconds:
            step_start = perf_counter()
            runtimes = self.step_debug(
                time_remaining=duration_seconds - self.state.time
            )
            step_end = perf_counter()
            steps += 1
            real_time_total += step_end - step_start
            simulation_time_total += self.state.dt
            collision_total += sum(self.state.collisions_this_step.values())
            for name, runtime in runtimes.items():
                module_totals[name] = module_totals.get(name, 0.0) + runtime

            report_period = int((step_end - run_start) // report_time)
            if report_period > last_report_period:
                elapsed = step_end - run_start
                progress = self.state.time - simulation_start
                percentage = 100 * self.state.time / duration_seconds
                remaining = (
                    elapsed * (duration_seconds - self.state.time) / progress
                    if progress > 0
                    else float("inf")
                )
                print(f"Debug report at {elapsed:.2f} s: {steps} steps")
                print(
                    f"  Completed simulation time: {self.state.time:.6f} / "
                    f"{duration_seconds:.6f} s ({percentage:.2f}%)"
                )
                print(f"  Expected real time remaining: {remaining:.2f} s")
                for name, total in module_totals.items():
                    print(f"  Average {name} runtime: {total / steps:.6f} s")
                print(
                    f"  Average overall step runtime: {real_time_total / steps:.6f} s"
                )
                print(
                    f"  Average simulation step length: {simulation_time_total / steps:.6f} s"
                )
                print(f"  Average collisions per step: {collision_total / steps:.6f}")
                last_report_period = report_period
                module_totals.clear()
                steps = 0
                real_time_total = simulation_time_total = collision_total = 0.0

        if hasattr(self.recorder, "finish"):
            self.recorder.finish(self.state)
        return self.state

    def _build_state(
        self,
        config_file_path: str | None = None,
        seed: int | None = None,
        overload_module_paths: dict | None = None,
    ):
        # config is imported either from the path provided, or from it's default location in tools.core.config
        if config_file_path is None:
            import tools.core.config.default_config as config
        else:
            config = self._load_module(config_file_path)

        module_configs = overload_module_paths.copy()
        for key in overload_module_paths:
            if overload_module_paths[key] is None:
                module_configs[key] = self._load_module(
                    config.default_module_paths[key]
                )
            else:
                module_configs[key] = self._load_module(overload_module_paths[key])

        initializer = import_module(
            getattr(config, "initializer_module", "tools.core.initializer")
        )

        self.config = config
        self.initializer = initializer
        if seed is None:
            default_seed = getattr(config, "default_seed", None)
            if default_seed is not None:
                seed = default_seed
                print(f"falling back on config default_seed: {seed}")
            else:
                seed = 1000
                print(
                    "No config default seed, and no seed provided. Running default seed of 1000. Did you mean to input a seed?"
                )

        return initializer.build_state(config, seed, module_configs)

    @staticmethod
    def _load_module(module_file_path: str | None = None):
        import importlib.util

        path = (PROJECT_ROOT / module_file_path).resolve()
        name = path.stem
        if not path.is_file():
            raise FileNotFoundError(f"File not found at: {path}")

        spec = importlib.util.spec_from_file_location(name, str(path))
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not load spec from {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        return module

    def _dt_calculate(self):
        """Estimate shell rates over a rolling window of simulation seconds.

        Keep the whole timestep overlapping the window's oldest boundary: exact
        event times within each completed timestep are unavailable.
        """
        if self.state.time > self.last_recorded_time:
            counts = np.zeros(len(self.state.active_counts), dtype=int)
            for (first, second), count in self.state.collisions_this_step.items():
                counts[first[1]] += count
            self.collision_history.append(
                (self.last_recorded_time, self.state.time, counts)
            )
            self.collision_counts_in_window += counts
            self.last_recorded_time = self.state.time

        cutoff = self.state.time - self.collision_window_seconds
        while self.collision_history and self.collision_history[0][1] <= cutoff:
            _, _, counts = self.collision_history.popleft()
            self.collision_counts_in_window -= counts

        if not self.collision_history:
            return self.config.dt

        elapsed = self.state.time - self.collision_history[0][0]
        rate_upper = gamma.ppf(0.95, a=self.collision_counts_in_window + 1) / elapsed
        dt = min(self.config.dt_max, self.mu_limit / max(rate_upper))
        dt = max(self.config.dt_min, dt)
        return dt
