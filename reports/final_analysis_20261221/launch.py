"""Study-only startup shim; existing simulation source files remain untouched.

The checked-in physical.py uses np without importing numpy. Supply that single
missing global while executing its otherwise unchanged source, then run a script
or pytest in this process. This shim changes no numerical or physical setting.
"""

import importlib.util
import json
import runpy
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/experiments"))
name = "tools.core.config.physical"
path = ROOT / "src/tools/core/config/physical.py"
spec = importlib.util.spec_from_file_location(name, path)
module = importlib.util.module_from_spec(spec)
module.__dict__["np"] = np
sys.modules[name] = module
spec.loader.exec_module(module)

if __name__ == "__main__":
    target = sys.argv.pop(1)
    if target == "pytest":
        import pytest

        raise SystemExit(pytest.main(sys.argv[1:]))
    sys.argv[0] = target
    runpy.run_path(target, run_name="__main__")
