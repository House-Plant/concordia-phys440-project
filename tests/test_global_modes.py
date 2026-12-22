"""Exercise the actual public config paths and isolate tau from other changes."""
import numpy as np
import pytest

from tools.core.controller import controller
from tools.core.config import individual_config, tau_config, full_config, opt_config
from tools.collision.minimal import CollisionModule as MinimalCollision
from tools.fragmentation.minimal import FragmentationModule as MinimalFragmentation
from tools.acceleration.collision import CollisionModule as FullCollision
from tools.acceleration.fragmentation import FragmentationModule as FullFragmentation


def config(mode):
    return controller._load_module(f"src/tools/core/config/{mode}_config.py")


def module_config(cfg, key):
    return controller._load_module(cfg.default_module_paths[key])


def test_individual_and_tau_differ_only_in_collision_sampler_and_output():
    a, b = config("individual"), config("tau")
    for name in vars(a):
        if not name.startswith("_") and name not in ("np", "default_module_paths"):
            np.testing.assert_equal(getattr(a, name), getattr(b, name))
    assert {k for k in a.default_module_paths
            if a.default_module_paths[k] != b.default_module_paths[k]} == {"ccp", "rcp"}
    ac, bc = module_config(a, "ccp"), module_config(b, "ccp")
    for name in vars(ac):
        if not name.startswith("_") and name not in ("sampling", "hybrid", "adaptive_hybrid", "np"):
            np.testing.assert_equal(getattr(ac, name), getattr(bc, name))
    assert ac.reuse_surviving_targets and bc.reuse_surviving_targets
    assert ac.sampling == "compiled" and bc.sampling == "hybrid"
    assert not ac.hybrid and bc.hybrid
    assert not ac.adaptive_hybrid and bc.adaptive_hybrid
    assert full_config.default_module_paths == opt_config.default_module_paths
    assert full_config.default_module_paths is not opt_config.default_module_paths
    for mode in (individual_config, tau_config, full_config):
        for name in ("dt", "dt_min", "dt_max", "n", "alpha", "collision_window_seconds"):
            assert getattr(mode, name) == getattr(opt_config, name)
        assert mode.default_module_paths["scp"] == opt_config.default_module_paths["scp"]
        assert mode.default_module_paths["acp"] == opt_config.default_module_paths["acp"]
    assert len({module_config(m, "rcp").output_path for m in (
        individual_config, tau_config, full_config
    )}) == 3


@pytest.mark.parametrize("mode", ["individual", "tau", "full"])
def test_global_mode_load_and_short_run(mode, tmp_path, monkeypatch):
    cfg = config(mode)
    recorder = tmp_path / "recorder_config.py"
    recorder.write_text(
        'from tools.recorder.config.default_config import *\n'
        f'output_path = {str(tmp_path / "simulation.csv")!r}\n'
    )
    sim = controller(
        f"src/tools/core/config/{mode}_config.py", seed=42,
        overload_recorder_config_path=str(recorder),
    )
    c, f = sim.collision.config, sim.fragmentation.config
    assert c.module_name == module_config(cfg, "ccp").module_name
    assert f.module_name == module_config(cfg, "fgp").module_name
    if mode == "full":
        assert isinstance(sim.collision, FullCollision)
        assert isinstance(sim.fragmentation, FullFragmentation)
        assert c.hybrid and f.hybrid and c.reuse_surviving_targets
        assert f.parallel_shells == 4
    else:
        assert isinstance(sim.collision, MinimalCollision)
        assert isinstance(sim.fragmentation, MinimalFragmentation)
        assert f.sampling == "compiled" and not f.hybrid
        assert f.cdf_tables and f.scalar_bookkeeping and f.cached_pairs
        assert f.parallel_shells == 0
        assert c.hybrid == (mode == "tau")
        assert c.reuse_surviving_targets
        assert c.sampling == ("hybrid" if mode == "tau" else "compiled")
        import tools.fragmentation.breakup_sampling as sampling
        def forbidden(*args, **kwargs):
            pytest.fail("Individual breakup mode invoked bulk responses")
        monkeypatch.setattr(sampling, "prepare_responses", forbidden)
        monkeypatch.setattr(sampling, "aggregate_response", forbidden)
    try:
        sim.run(125_000)
        assert sim.state.time == 125_000
        for name in ("active", "derelict", "debris"):
            counts = getattr(sim.state, name + "_counts")
            masses = getattr(sim.state, name + "_total_mass_kg")
            assert np.all(counts >= 0)
            assert np.all(np.isfinite(masses))
            assert np.all(masses >= -1e-8)
        assert (tmp_path / "simulation.csv").is_file()
        if mode != "full":
            assert sim.fragmentation.totals["bulk_breakups"] == 0
        if mode == "individual":
            assert getattr(sim.collision, "bulk_events", 0) == 0
    finally:
        executor = getattr(sim.fragmentation, "_executor", None)
        if executor is not None:
            executor.shutdown()
