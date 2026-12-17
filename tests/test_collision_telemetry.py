"""Event diagnostics must follow actual classification without changing dynamics."""

import numpy as np
import pytest

from tests.test_fragmentation import make_state
from tools.acceleration.fragmentation import FragmentationModule as FastFragmentation
from tools.fragmentation.fragmentation import FragmentationModule
from tools.test_tools.fragmentation_opt_3 import (
    FragmentationModule as DefaultFragmentation,
)


@pytest.mark.parametrize(
    "module_class", [FragmentationModule, DefaultFragmentation, FastFragmentation]
)
def test_processed_event_counts_by_shell_match_global_totals(module_class):
    state = make_state()
    state.collisions_this_step = {
        (("active", 1, 0, 0), ("active", 1, 0, 0)): 2,
        (("active", 1, 0, 0), ("debris", 1, 0, 4)): 3,
        (("debris", 1, 0, 4), ("debris", 1, 0, 4)): 4,
        (("debris", 2, 0, 4), ("debris", 2, 0, 4)): 5,
    }
    model = module_class({})
    model.step(state)
    summary = model.last_step
    np.testing.assert_array_equal(
        summary["collision_events_by_shell"], [[0, 0], [6, 3], [0, 0]]
    )
    assert summary["catastrophic_events"] == 6
    np.testing.assert_array_equal(
        summary["catastrophic_active_events_per_shell"], [0, 2, 0]
    )
    assert summary["noncatastrophic_events"] == 3
    assert summary["skipped_events"] == 5
    np.testing.assert_array_equal(
        model.totals["collision_events_by_shell"], summary["collision_events_by_shell"]
    )
