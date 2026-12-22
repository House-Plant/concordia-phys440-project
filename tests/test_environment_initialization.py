from importlib import import_module
from types import SimpleNamespace

import numpy as np

from tools.reference.config import core_config as default
from tools.core.initializer import build_state


def build_normal_state(tmp_path, **overrides):
    config = SimpleNamespace(
        **{k: v for k, v in vars(default).items() if not k.startswith("_")}
    )
    vars(config).update(overrides)
    modules = {
        key: SimpleNamespace(
            **{
                name: value
                for name, value in vars(import_module(module)).items()
                if not name.startswith("_")
            }
        )
        for key, module in {
            "ccp": "tools.reference.config.collision_config",
            "fgp": "tools.reference.config.fragmentation_config",
            "scp": "tools.sourcesink.config.default_config",
            "acp": "tools.reference.config.atmosphere_config",
            "rcp": "tools.recorder.config.default_config",
        }.items()
    }
    modules["rcp"].output_path = tmp_path / "simulation.csv"
    modules["fgp"].print_summary_at_exit = False
    return build_state(config, 42, modules)


def test_default_environment_runs_normal_physics_cycle(tmp_path):
    state = build_normal_state(tmp_path)
    assert state.debris_counts.sum() == 52016044
    for module in (
        state.sourcesinkModule,
        state.collisionModule,
        state.fragmentationModule,
        state.atmospherModule,
    ):
        module.step(state)
    for population in ("active", "derelict", "debris"):
        assert np.all(getattr(state, f"{population}_counts") >= 0)
        mass = getattr(state, f"{population}_total_mass_kg")
        assert np.all(np.isfinite(mass))
        assert np.all(mass >= 0)


def test_joint_export_replaces_debris_and_preserves_supplied_mass(tmp_path):
    path = tmp_path / "joint.csv"
    path.write_text(
        "altitude_m,length_m,area_to_mass_m2_per_kg,count,mass_kg\n"
        "525000,0.03,0.2,100,0.007\n"
    )
    state = build_normal_state(tmp_path, initial_debris_population_path=path)
    assert state.debris_counts.sum() == 100
    np.testing.assert_allclose(state.debris_total_mass_kg.sum(), 0.7)
    assert state.active_counts.sum() == 16541
