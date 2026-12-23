"""Compile the two supplied TeX documents without touching the existing report."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

PACK = Path(__file__).resolve().parent


def main() -> None:
    if shutil.which("pdflatex") is None:
        raise SystemExit("pdflatex is required to compile the supplied TeX documents.")
    repository = PACK.parents[1]
    if (repository / ".git").exists():
        build = repository / "results/paper_results_pack_20261222/build"
        build.mkdir(parents=True, exist_ok=True)
    else:
        build = Path(tempfile.mkdtemp(prefix="phys440_paper_pack_"))
    for name in ["paper_insert_preview", "calculation_notes"]:
        command = [
            "pdflatex",
            "-interaction=nonstopmode",
            "-halt-on-error",
            f"-output-directory={build}",
            f"{name}.tex",
        ]
        for _ in range(2):
            result = subprocess.run(command, cwd=PACK, capture_output=True, text=True)
            if result.returncode:
                raise SystemExit(result.stdout[-6000:] + result.stderr)
        log = (build / f"{name}.log").read_text()
        if "Overfull" in log or "undefined references" in log:
            raise SystemExit(
                f"Inspect unresolved layout/reference warnings: {build / (name + '.log')}"
            )
        shutil.copy2(build / f"{name}.pdf", PACK / f"{name}.pdf")
        print(f"Compiled {name}.pdf")
    manifest = {}
    for path in sorted(PACK.rglob("*")):
        if (
            path.is_file()
            and path.name not in {"assets_manifest.json", ".DS_Store"}
            and "__pycache__" not in path.parts
        ):
            manifest[str(path.relative_to(PACK))] = {
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
    (PACK / "assets_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"Manifest updated: {len(manifest)} files. Existing report and simulation files unchanged."
    )


if __name__ == "__main__":
    main()
