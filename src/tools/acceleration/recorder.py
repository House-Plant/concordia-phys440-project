"""Compatibility entry point for the shared interval-based CSV recorder.

Recording is an observation policy, not an additional dynamics approximation:
populations are interval ENDPOINTS, events are accumulated, and dt_s is the
recorded interval. Sub-interval transients/event times are lost. The interval is
a project output choice, not a literature-derived physical scale; finish flushes
the final shorter interval. See tools.recorder.recorder for the single shared
implementation, so default and accelerated output cannot drift apart.
"""

from tools.recorder.recorder import RecorderModule as ReferenceRecorder


class RecorderModule(ReferenceRecorder):
    """Use the shared recorder with the accelerated output configuration."""
