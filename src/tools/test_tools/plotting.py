"""Plot simulation history saved by the recorder."""

import matplotlib.pyplot as plt
import pandas as pd


def plot_simulation_progress(recorder, *, show=True):
    """Save and optionally display progress plots from a recorder's CSV history.

    Save simulation_progress.png beside the CSV and return the Matplotlib figure.
    Pass show=False to generate the figure without opening a plot window.
    """
    # The recorder writes one row per shell; combine shells into one row per step.
    history = (
        pd.read_csv(recorder.output_path)
        .groupby("time_s")
        .agg(
            active_count=("active_count", "sum"),
            derelict_count=("derelict_count", "sum"),
            debris_count=("debris_count", "sum"),
            collision_events=("collision_events", "sum"),
            dt_s=("dt_s", "first"),
        )
    )
    seconds_per_year = 365.25 * 86400
    years = history.index / seconds_per_year

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True, layout="constrained")
    fig.suptitle("Simulation progress")

    for column, label in (
        ("active_count", "Active satellites"),
        ("derelict_count", "Derelict satellites"),
        ("debris_count", "Debris"),
    ):
        axes[0, 0].plot(years, history[column], label=label)
    axes[0, 0].set(title="Population", ylabel="Objects")
    axes[0, 0].set_yscale("symlog", linthresh=1)
    axes[0, 0].legend()

    axes[0, 1].step(years, history["collision_events"].cumsum(), where="post")
    axes[0, 1].set(title="Cumulative collisions", ylabel="Collision events")

    # Normalize by timestep length so changing dt does not inflate this plot.
    collision_rate = history["collision_events"] / history["dt_s"] * seconds_per_year
    axes[1, 0].plot(years, collision_rate)
    axes[1, 0].set(title="Collision activity", ylabel="Collisions per simulation year")

    axes[1, 1].plot(years[1:-1], history["dt_s"][1:-1] / 86400)
    axes[1, 1].set(title="Adaptive timestep", ylabel="Step length (days)")
    axes[1, 1].set_yscale("log")

    for ax in axes.flat:
        ax.grid(alpha=0.3)
    for ax in axes[1]:
        ax.set_xlabel("Simulation time (years)")

    plot_path = recorder.output_path.with_name("simulation_progress.png")
    fig.savefig(plot_path, dpi=160)
    print(f"Saved plot to {plot_path}")
    if show:
        plt.show()
    return fig
