"""Make the documented study import shim available to pytest subprocesses."""

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "launch.py"),
    run_name="study_import_bootstrap",
)
