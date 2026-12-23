"""Wait for the locked experiment grids, validate, and write reviewable results.

No report or simulation machinery is edited. A failed experiment stops final
publication rather than silently dropping a difficult trajectory.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = ROOT / "results/convergence_equivalence_20261222"


def write(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    temporary.replace(path)


def table(frame):
    lines = [
        "| " + " | ".join(frame.columns) + " |",
        "| " + " | ".join(["---"] * len(frame.columns)) + " |",
    ]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def report():
    data = HERE / "data"
    full = pd.read_csv(data / "full_tau_comparisons.csv")
    conditional = pd.read_csv(data / "conditional_tau_comparisons.csv")
    validation = json.loads((HERE / "validation.json").read_text())
    assert not validation["pending_conditional"] and not validation["pending_full"]
    assert validation["conditional_completed_replicates"] == 3584
    assert validation["full_completed_runs"] == 48
    main = full[(full.cap_s == 62500) & full.threshold_m.isin([0.001, 0.1])]
    supported = bool(main.ci95_within_5pct.all())
    joint = (
        "supported by the stated 95% interval criterion"
        if supported
        else "not established by the stated 95% interval criterion"
    )
    rows = []
    for row in full[full.threshold_m.isin([0.001, 0.1])].itertuples():
        rows.append(
            {
                "Cap (s)": f"{row.cap_s:,.0f}",
                "Minimum size": "1 mm" if row.threshold_m == 0.001 else "10 cm",
                "n per mode": row.n,
                "Mean difference": f"{100 * row.relative_mean_difference:+.2f}%",
                "95% interval": f"[{100 * row.ratio_ci95_low:+.2f}%, {100 * row.ratio_ci95_high:+.2f}%]",
                "Within 5%": str(row.ci95_within_5pct),
                "Within 10%": str(row.ci95_within_10pct),
            }
        )
    baseline_conditional = conditional[
        (conditional.epsilon == 0.005)
        & conditional.cap_s.isin([62500, 15625])
        & conditional.threshold_m.isin([0.001, 0.1])
    ]
    conditional_rows = []
    for row in baseline_conditional.itertuples():
        conditional_rows.append(
            {
                "Starting year": row.checkpoint_year,
                "Cap (s)": f"{row.cap_s:,.0f}",
                "Size": "1 mm" if row.threshold_m == 0.001 else "10 cm",
                "Mean endpoint difference": f"{100 * row.relative_mean_difference:+.3f}%",
                "95% interval": f"[{100 * row.ratio_ci95_low:+.3f}%, {100 * row.ratio_ci95_high:+.3f}%]",
                "Leaped collisions": f"{100 * row.mean_leaped_fraction:.1f}%",
            }
        )
    text = f"""# Collision tau-leaping validation results

The complete planned experiment finished and passed saved-output/source checks. The default-cap, default-epsilon claim of joint mean-population equivalence within ±5% is **{joint}**. See the actual intervals below; a failure to establish this precision is not automatically evidence of a large bias.

## Complete 50+100-year trajectories

Both public modes use the original-based pair-processing modules and identical individual mass-corrected breakup sampling. No aggregate breakup responses are used. The default cap has 16 independent seed blocks per mode; the quarter cap has eight. Timing pilots are excluded. Differences are ratios of arithmetic means, rather than ratios of medians or means of logged counts.

{table(pd.DataFrame(rows))}

Both primary size thresholds must meet the prespecified band for a joint default-cap statement. Intervals spanning the band boundary are inconclusive at that precision. `tost_p_5pct` and `tost_p_10pct` are also retained as normal-approximation diagnostics, especially cautiously for these small, skewed full-horizon samples. The primary descriptive criterion here uses the conservative 95% bootstrap interval.

## Conditional continuation checks

Each cell has 128 continuations lasting 6,250,000 seconds (approximately 0.198 years), from an identical saved year-100 or year-150 population. These are conditional tests, not additional 150-year simulations.

{table(pd.DataFrame(conditional_rows))}

The full epsilon grid and four-level outer-step grid are in the CSVs. The epsilon guard is tested at 0.005, 0.0025, 0.00005 and 0.0000005 for two outer caps. Actual leaped-event fractions show whether a tighter guard changes the sampler. A halving that leaves every eligibility decision unchanged cannot establish tau accuracy by itself.

Check `scaled_increment_difference` and its interval alongside the endpoint difference. This normalizes the mean increment difference by the non-leaping ensemble's mean absolute increment; it exposes changes hidden by a large shared initial inventory. The secondary ±10% increment band is distinct from the primary ±5% endpoint band.

## Timestep convergence is separate

`nonleaping_step_comparisons.csv` compares each outer cap with 7,812.5 s in the conditional non-leaping ensembles. `full_nonleaping_step_comparisons.csv` compares the complete coarse and quarter-step trajectories on their eight common seeds. The finest sampled result is a reference, not proof of exact continuous dynamics. No convergence order is fitted through Monte Carlo noise.

## What to use in the paper

Use the complete-trajectory graph to address long-horizon mean agreement, and the conditional increment/step graphs to separate tau control from outer-step effects. Report the numerical difference, interval, ensemble size and tested scenario. A nonsignificant difference alone is insufficient to claim equivalence; do not turn an unresolved interval into a statement that the methods are the same. Mean agreement also does not establish agreement in every realization or tail probability.

This study isolates collision tau leaping. Bulk breakup response calibration, physical-input uncertainty, spatial/age-grid refinement and equivalence of the full production backend to the public tau backend are outside its scope. The simulation machinery and existing report remain unchanged.

See [PLAN.md](PLAN.md) for the literature-based design and all prespecified settings, [data/](data/) for raw extracts and statistics, [figures/](figures/) for PNGs, and [leaping_validation_figures.tex](leaping_validation_figures.tex) for captioned imports. All published plots use complete ensembles, and confidence intervals describe mean-estimation uncertainty rather than realization percentiles.
"""
    (HERE / "RESULTS.md").write_text(text)


def package():
    source = HERE / "source"
    source.mkdir(exist_ok=True)
    for image in (HERE / "figures").glob("*.png"):
        shutil.copy2(image, source / image.name)
    shutil.copy2(
        HERE / "convergence_references.bib", source / "convergence_references.bib"
    )
    tex = r"""% Requires \usepackage{graphicx,float}; source/ is beside the main TeX file.
\subsection{Leaping and non-leaping ensemble averages}
\begin{figure}[H]
\centering
\includegraphics[width=\linewidth]{source/full_leaping_equivalence.png}
\caption{Final mean debris populations after 50 years of linear launches and 100 no-launch years, with 90\% PMD. Non-leaping and tau modes share the same physical inputs and individual breakup sampler. Each mode has 16 realizations at 62,500 s and eight at 15,625 s; whiskers show 95\% bootstrap intervals for the arithmetic means, rather than realization spread.}
\label{fig:full-leaping-equivalence}
\end{figure}

\subsection{Outer-timestep sensitivity without leaping}
\begin{figure}[H]
\centering
\includegraphics[width=\linewidth]{source/nonleaping_timestep_convergence.png}
\caption{Conditional non-leaping timestep comparisons from common year-100 and year-150 states, with 128 continuations per setting over approximately 0.198 years. Mean population-change differences are measured against the 7,812.5 s reference and normalized by its mean absolute population change. Whiskers are paired 95\% bootstrap intervals; the finest-level difference is zero by definition, and is not an exact physical solution.}
\label{fig:nonleaping-timestep-convergence}
\end{figure}

\subsection{Tau-control sensitivity at fixed outer timesteps}
\begin{figure}[H]
\centering
\includegraphics[width=\linewidth]{source/conditional_increment_equivalence.png}
\caption{Tau-minus-non-leaping mean population-change differences from matched year-100 and year-150 states over approximately 0.198 years. Each setting uses 128 independent seed blocks; differences are normalized by the non-leaping ensemble's mean absolute population change. Curves distinguish outer timestep caps, whiskers are paired 95\% bootstrap intervals, and shading marks the prespecified secondary $\pm10\%$ increment band. Epsilon controls the expected-exposure eligibility guard, not an independently adapted leap duration.}
\label{fig:conditional-tau-increment}
\end{figure}
"""
    (HERE / "leaping_validation_figures.tex").write_text(tex)
    manifest = {}
    for path in sorted(HERE.rglob("*")):
        if (
            path.is_file()
            and "__pycache__" not in path.parts
            and path.name not in {"assets_manifest.json", ".DS_Store"}
        ):
            manifest[str(path.relative_to(HERE))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    write(HERE / "assets_manifest.json", manifest)
    with zipfile.ZipFile(
        HERE.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED
    ) as archive:
        for relative in [*manifest, "assets_manifest.json"]:
            archive.write(HERE / relative, relative)


def main():
    (HERE / "STATUS.md").write_text(
        "Experiments are running. The final report will be written only after all planned cells and trajectories pass validation. See PLAN.md for the design.\n"
    )
    while True:
        progress = {}
        complete = True
        for stage in ["conditional", "full"]:
            path = RAW / f"completed_{stage}.json"
            if not path.exists():
                complete = False
                statuses = RAW / f"status_{stage}.json"
                progress[stage] = (
                    len(json.loads(statuses.read_text())) if statuses.exists() else 0
                )
                continue
            data = json.loads(path.read_text())
            if any(
                row.get("status") != "complete" or row.get("returncode") != 0
                for row in data["statuses"]
            ):
                write(
                    HERE / "finalization.json",
                    dict(status="failed_experiments", stage=stage),
                )
                (HERE / "STATUS.md").write_text(
                    f"The {stage} batch contains failed or incomplete trajectories. "
                    "Their outputs are retained. Complete-study publication was withheld; "
                    "inspect finalization.json and the raw worker logs.\n"
                )
                raise SystemExit(
                    "Failed trajectories retained; final publication withheld."
                )
            progress[stage] = len(data["statuses"])
        write(HERE / "progress.json", progress)
        if not complete:
            (HERE / "STATUS.md").write_text(
                "# Experiment status\n\n"
                f"Updated {datetime.now().astimezone().isoformat(timespec='seconds')}.\n\n"
                f"- Conditional cells finished: {progress.get('conditional', 0)}/28 "
                "(128 continuations per cell).\n"
                f"- Full 150-year trajectories finished: {progress.get('full', 0)}/48.\n\n"
                "The complete report, PNGs and captioned TeX will be finalized after "
                "both batches pass validation. See PLAN.md for the fixed design and "
                "progress.json for machine-readable progress.\n"
            )
        if complete:
            break
        time.sleep(30)
    result = subprocess.run(
        [sys.executable, str(HERE / "analyze.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    (RAW / "final_analysis.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        write(
            HERE / "finalization.json",
            dict(status="validation_failed", returncode=result.returncode),
        )
        (HERE / "STATUS.md").write_text(
            "All experiment batches ended, but final validation needs inspection. "
            "Publication was withheld. See results/convergence_equivalence_20261222/final_analysis.log.\n"
        )
        raise SystemExit(result.stdout + result.stderr)
    report()
    (HERE / "STATUS.md").write_text(
        "The complete experiment has finished. See RESULTS.md, validation.json, data/, and figures/.\n"
    )
    write(
        HERE / "finalization.json",
        dict(status="complete", conditional_replicates=3584, full_trajectories=48),
    )
    package()
    print("Complete study validated, summarized, and packaged.", flush=True)


if __name__ == "__main__":
    main()
