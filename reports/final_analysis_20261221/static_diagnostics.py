"""Read-only conditional rate calculations and analytic launch drivers.

Run via launch.py. Constructs full mode with a study-local recorder destination;
it never advances a trajectory or changes existing source/config files.
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from common import YEAR, write_config

from tools.core.controller import PROJECT_ROOT, controller
from tools.sourcesink.projections import LaunchProjection

HERE = Path(__file__).resolve().parent
DATA = PROJECT_ROOT / "results/final_analysis_20261221"


def main():
    directory = DATA / "static_diagnostics"
    directory.mkdir(exist_ok=True)
    path = write_config(
        directory / "recorder_config.py",
        "tools.recorder.config.full_config",
        output_path=str(directory / "unused_recorder.csv"),
    )
    sim = controller(
        "src/tools/core/config/full_config.py",
        seed=42,
        overload_recorder_config_path=path,
    )
    state = sim.state
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    rows = []
    inputs = []
    for i, (low, high) in enumerate(
        zip(state.length_edges_m[:-1], state.length_edges_m[1:])
    ):
        length = np.sqrt(low * high)
        inputs.append(
            dict(
                length_lower_m=low,
                length_upper_m=high,
                representative_length_m=length,
                active_debris_avoidance_probability=float(
                    sim.collision.avoidance_probability(
                        "active", "debris", 1.0, length / 2
                    )
                ),
                noncatastrophic_active_disabling_probability=float(
                    sim.fragmentation.disabling_probability(state, ("debris", 0, i, 0))
                ),
                minimum_reference_mass_kg=float(state.debris_mass_kg[i].min()),
                maximum_reference_mass_kg=float(state.debris_mass_kg[i].max()),
            )
        )
    pd.DataFrame(inputs).to_csv(
        HERE / "tables/size_dependent_model_inputs.csv", index=False
    )
    x = np.geomspace(0.001, 10, 400)
    avoid = sim.collision.avoidance_probability("active", "debris", 1.0, x / 2)
    disable = 10 ** np.interp(
        np.log10(x), np.log10([0.001, 0.01, 0.1]), np.log10([0.0001, 0.1, 1])
    )
    physical_fig, physical_ax = plt.subplots(figsize=(8, 4))
    physical_ax.loglog(
        x, avoid, label="Avoidance probability (maximum 99%)", color="#246999"
    )
    physical_ax.loglog(
        x,
        disable,
        label="Mission loss given a noncatastrophic active hit",
        color="#a12746",
    )
    for d in inputs[:4]:
        physical_ax.scatter(
            d["representative_length_m"],
            d["active_debris_avoidance_probability"],
            color="#246999",
        )
        physical_ax.scatter(
            d["representative_length_m"],
            d["noncatastrophic_active_disabling_probability"],
            color="#a12746",
        )
    physical_ax.set_xlabel(
        "Inactive object's characteristic length / equivalent diameter (m)"
    )
    physical_ax.set_ylabel("Model probability")
    physical_ax.set_ylim(0.00007, 1.5)
    physical_ax.legend(fontsize=8)
    physical_ax.grid(alpha=0.2)
    physical_ax.set_title(
        "Maximum avoidance and size-dependent disabling are different assumptions"
    )
    physical_fig.text(
        0.5,
        -0.015,
        "Curves are model inputs, not measured fleet performance. Dots mark the geometric bin representatives.",
        ha="center",
        fontsize=8,
    )
    physical_fig.tight_layout()
    for suffix in ("png", "pdf", "svg"):
        physical_fig.savefig(
            HERE / "figures" / f"14_avoidance_and_disabling.{suffix}",
            dpi=220,
            bbox_inches="tight",
        )
    plt.close(physical_fig)
    t = np.linspace(0, 50, 501)
    for scenario in ("constant", "linear", "moderate", "high"):
        projection = LaunchProjection.from_satcat(
            PROJECT_ROOT / "data/raw/satcat.csv",
            state.shell_edges_m,
            (2023, 2024, 2025),
            scenario,
        )
        annual = [
            projection.expected_launches(float(v), 0.001).sum() / 0.001 for v in t
        ]
        axes[0].plot(t, annual, label=scenario)
        axes[1].plot(
            t,
            [projection.expected_launches(0, float(v)).sum() for v in t],
            label=scenario,
        )
        for end in (20, 30, 50, 200):
            rows.append(
                dict(
                    scenario=scenario,
                    years=end,
                    expected_payloads=projection.expected_launches(0, end).sum(),
                    annual_payload_rate_at_end=projection.expected_launches(
                        end, 1e-5
                    ).sum()
                    / 1e-5,
                )
            )
    axes[0].set_ylabel("Expected payloads per year")
    axes[1].set_ylabel("Expected cumulative payloads")
    for ax in axes:
        ax.set_xlabel("Elapsed launch years")
        ax.grid(alpha=0.2)
        ax.legend()
    fig.suptitle(
        "Linear launch growth is a strong extrapolation of the fitted initial trend"
    )
    fig.tight_layout()
    for suffix in ("png", "pdf", "svg"):
        fig.savefig(
            HERE / "figures" / f"12_launch_drivers.{suffix}",
            dpi=220,
            bbox_inches="tight",
        )
    plt.close(fig)
    pd.DataFrame(rows).to_csv(HERE / "tables/launch_drivers.csv", index=False)
    rates = []
    for year in (0, 50, 100, 150):
        if year:
            path = (
                DATA / "cases/growth_baseline_g50_p0.9_s42" / f"state_year_{year}.npz"
            )
            with np.load(path) as snapshot:
                for name in (
                    "active_counts",
                    "derelict_counts",
                    "debris_counts",
                    "active_total_mass_kg",
                    "derelict_total_mass_kg",
                    "debris_total_mass_kg",
                ):
                    setattr(state, name, snapshot[name].copy())
        for shell in range(len(state.active_counts)):
            entities, counts = sim.collision.get_shell_entities(state, shell)
            channels, coefficients = sim.collision.get_collision_channels(
                state, entities, shell
            )
            physical_rates = sim.collision.get_collision_rates(
                channels, coefficients, counts
            )
            for (i, j), rate in zip(channels, physical_rates):
                if rate == 0:
                    continue
                a, b = entities[i], entities[j]
                ma, mb = (
                    sim.fragmentation.entity_mass(state, a),
                    sim.fragmentation.entity_mass(state, b),
                )
                for speed in (8000, 10000, 12000):
                    energy = 0.5 * min(ma, mb) * speed**2 / max(ma, mb)
                    rates.append(
                        dict(
                            snapshot_year=year,
                            seed=42,
                            shell_index=shell,
                            altitude_km=(
                                state.shell_edges_m[shell]
                                + state.shell_edges_m[shell + 1]
                            )
                            / 2000,
                            pair=sim.fragmentation.pair_type(a, b),
                            first_length_bin=a[2] if a[0] == "debris" else -1,
                            second_length_bin=b[2] if b[0] == "debris" else -1,
                            speed_m_s=speed,
                            catastrophic=energy
                            >= sim.fragmentation.catastrophic_threshold,
                            expected_events_per_year=rate * YEAR * speed / 10000,
                        )
                    )
    frame = pd.DataFrame(rates)
    frame.to_csv(HERE / "tables/conditional_channel_rates.csv", index=False)
    summary = (
        frame.groupby(["snapshot_year", "speed_m_s", "pair", "catastrophic"])
        .expected_events_per_year.sum()
        .reset_index()
    )
    summary.to_csv(HERE / "tables/conditional_rate_summary.csv", index=False)
    print(pd.DataFrame(rows).to_string(index=False))
    print(
        "Conditional rates use frozen observed state, not a forecast, and the speed alternatives do not evolve that state."
    )


if __name__ == "__main__":
    main()
