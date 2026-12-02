"""Population snapshots at fixed simulated intervals; retain every event count."""

import numpy as np

from tools.recorder.recorder import RecorderModule as ReferenceRecorder


class _Snapshot:
    def __init__(self, state, dt, counts):
        self.state = state
        self.dt = dt
        self.counts = counts

    def __getattr__(self, name):
        return getattr(self.state, name)

    def get_collisions_this_step(self):
        return {
            (("active", s, 0, 0), ("derelict", s, 0, 0)): int(n)
            for s, n in enumerate(self.counts)
            if n
        }


class RecorderModule(ReferenceRecorder):
    def __init__(self, config):
        super().__init__(config)
        self.interval = float(getattr(config, "record_interval_seconds", 0))
        if not np.isfinite(self.interval) or self.interval < 0:
            raise ValueError("record_interval_seconds must be finite and nonnegative")
        self.last_time = None
        self.pending = None

    def step(self, state):
        if self.last_time is None:
            self.last_time = state.time - state.dt
            self.pending = np.zeros(len(state.active_counts), dtype=np.int64)
        for (a, b), n in state.collisions_this_step.items():
            self.pending[a[1]] += n
        if state.time - self.last_time >= self.interval:
            self.finish(state)

    def finish(self, state):
        if self.last_time is not None and state.time > self.last_time:
            super().step(_Snapshot(state, state.time - self.last_time, self.pending))
            self.last_time = state.time
            self.pending.fill(0)
