"""Audit historical full-backend runs before using their 10-seed ensembles."""

import ast
import hashlib
import json
import subprocess
from pathlib import Path

from common import config_values, write_json

from tools.core.controller import PROJECT_ROOT, controller

OUT = PROJECT_ROOT / "results/final_analysis_20261221"
ARCHIVE = PROJECT_ROOT / "results/experiments/growth_1796258060810452000"
OLD_COMMIT = "a2903d7"
EXTRA_METHODS = {
    "get_entity_count",
    "get_entity_mean_mass",
    "remove_debris_cell",
    "add_debris_histogram",
}
TELEMETRY = {"collision_events_by_shell", "catastrophic_active_events_per_shell"}


class Canonical(ast.NodeTransformer):
    """Remove relocations, documentation, and explicitly identified observation-only additions."""

    def visit_Import(self, node):
        return None

    def visit_ImportFrom(self, node):
        return None

    def visit_Expr(self, node):
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return None
        return self.generic_visit(node)

    def visit_FunctionDef(self, node):
        if node.name in EXTRA_METHODS:
            return None
        if (
            node.name == "common_fragmentation"
            and node.args.args[-1].arg == "events_by_shell"
        ):
            node.args.args.pop()
            node.args.defaults.pop()
        return self.generic_visit(node)

    def visit_Dict(self, node):
        keep = [
            i
            for i, k in enumerate(node.keys)
            if not (isinstance(k, ast.Constant) and k.value in TELEMETRY)
        ]
        node.keys = [node.keys[i] for i in keep]
        node.values = [node.values[i] for i in keep]
        return self.generic_visit(node)

    def visit_AugAssign(self, node):
        if any(
            isinstance(n, ast.Constant) and n.value in TELEMETRY
            for n in ast.walk(node.target)
        ):
            return None
        return self.generic_visit(node)

    def visit_If(self, node):
        # New branches write diagnostics only. Remove empty branches after pruning.
        if ast.unparse(node.test) == "events_by_shell is not None":
            return None
        self.generic_visit(node)
        if not node.body:
            return None
        return node

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id == "common_fragmentation":
            if (
                isinstance(node.args[-1], ast.Subscript)
                and ast.unparse(node.args[-1]) == "summary['collision_events_by_shell']"
            ):
                node.args.pop()
        return self.generic_visit(node)


def canonical(text):
    return ast.dump(Canonical().visit(ast.parse(text)), include_attributes=False)


def main():
    old = json.loads(
        (ARCHIVE / "linear_g50_pmd0.9_seed42_baseline/metadata.json").read_text()
    )
    mapping = {
        "src/tools/acceleration/collision.py": "src/tools/collision/full.py",
        "src/tools/acceleration/fragmentation.py": "src/tools/fragmentation/full.py",
        "src/tools/acceleration/kernels.py": "src/tools/core/compiled_kernels.py",
        "src/tools/acceleration/responses.py": "src/tools/fragmentation/responses.py",
        "src/tools/acceleration/binomial_tables.py": "src/tools/fragmentation/binomial_tables.py",
        "src/tools/acceleration/atmosphere.py": "src/tools/atmosphere/atmosphere.py",
        "src/tools/test_tools/fragmentation_opt_3.py": "src/tools/reference/fragmentation_opt_3.py",
        "src/tools/test_tools/collision_opt.py": "src/tools/reference/collision_opt.py",
        "src/tools/atmosphere/atmosphere.py": "src/tools/reference/atmosphere.py",
        "src/tools/fragmentation/fragmentation.py": "src/tools/reference/fragmentation.py",
        "src/tools/core/state.py": "src/tools/core/state.py",
        "src/tools/core/controller.py": "src/tools/core/controller.py",
        "src/tools/core/initializer.py": "src/tools/core/initializer.py",
        "src/tools/core/randomness.py": "src/tools/core/randomness.py",
        "src/tools/sourcesink/sourcesink.py": "src/tools/sourcesink/sourcesink.py",
        "src/tools/sourcesink/projections.py": "src/tools/sourcesink/projections.py",
        **{
            p: p
            for p in old["sha256"]
            if p.startswith("src/tools/data_import/") or p.startswith("data/raw/")
        },
    }
    checks = []
    for previous, current in mapping.items():
        current_bytes = (PROJECT_ROOT / current).read_bytes()
        expected = old["sha256"].get(previous)
        if hashlib.sha256(current_bytes).hexdigest() == expected:
            checks.append(
                dict(previous=previous, current=current, equality="byte identical")
            )
            continue
        previous_bytes = subprocess.check_output(
            ["git", "show", f"{OLD_COMMIT}:{previous}"]
        )
        hash_matches = hashlib.sha256(previous_bytes).hexdigest() == expected
        equivalent = current.endswith(".py") and canonical(
            previous_bytes.decode()
        ) == canonical(current_bytes.decode())
        checks.append(
            dict(
                previous=previous,
                current=current,
                archive_hash_matches_commit=hash_matches,
                equality="AST identical after documented import/doc/telemetry/new-unused-method pruning"
                if equivalent and hash_matches
                else "REVIEW REQUIRED",
            )
        )
    configs = {}
    for key, path in (
        ("core_config", "src/tools/core/config/full_config.py"),
        ("collision_config", "src/tools/collision/config/full_config.py"),
        ("fragmentation_config", "src/tools/fragmentation/config/full_config.py"),
        ("atmosphere_config", "src/tools/atmosphere/config/default_config.py"),
    ):
        current = json.loads(
            json.dumps(
                config_values(controller._load_module(path)),
                default=lambda v: v.tolist(),
            )
        )
        diffs = {
            k: dict(previous=v, current=current.get(k))
            for k, v in old[key].items()
            if k not in ("module_name", "default_module_paths") and current.get(k) != v
        }
        configs[key] = diffs
    current = json.loads(
        json.dumps(
            config_values(
                controller._load_module("src/tools/sourcesink/config/linear_config.py")
            ),
            default=lambda v: v.tolist(),
        )
    )
    configs["growth_config"] = {
        k: dict(previous=v, current=current.get(k))
        for k, v in old["growth_config"].items()
        if k != "module_name" and current.get(k) != v
    }
    repro = []
    pilot = OUT / "pilot_shim/linear_g50_pmd0.9_seed42_baseline/summary.json"
    if pilot.exists():
        a = json.loads(pilot.read_text())[0]
        b = json.loads(
            (ARCHIVE / "linear_g50_pmd0.9_seed42_baseline/summary.json").read_text()
        )[0]
        diffs = {
            k: (b[k], v) for k, v in a.items() if k in b and k != "wall_s" and b[k] != v
        }
        repro.append(
            dict(
                case="50+100 years; PMD90%; seed42; original experiment runner",
                differences=diffs,
            )
        )
    for path in sorted((OUT / "cases").glob("growth_*/summary.json")):
        a = json.loads(path.read_text())
        name = f"linear_g{a['growth_years']:g}_pmd{a['pmd']:g}_seed{a['seed']}_baseline"
        b = json.loads((ARCHIVE / name / "summary.json").read_text())[0]
        diffs = {
            k: (b[k], v) for k, v in a.items() if k in b and k != "wall_s" and b[k] != v
        }
        repro.append(dict(case=name, differences=diffs))
    result = dict(
        archive=str(ARCHIVE),
        old_commit=OLD_COMMIT,
        source_checks=checks,
        config_differences=configs,
        reproductions=repro,
        note="New recorder telemetry adds counters only. Added state scalar methods are unused by full mode. AST audit deliberately excludes imports and documentation; the explicit relocation map is retained for review.",
    )
    write_json(OUT / "archive_audit.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
