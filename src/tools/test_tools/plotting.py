"""Plot simulation history saved by the recorder."""

import matplotlib.pyplot as plt
import pandas as pd

SECONDS_PER_YEAR = 365.25 * 86400


def load_history(recorder):
    """Read the recorder's CSV and combine shells into one row per timestep."""
    data = pd.read_csv(recorder.output_path)
    columns = ["active_count", "derelict_count", "debris_count", "collision_events"]
    columns += [
        column
        for column in data
        if column.startswith(("debris_under_", "active_age_", "derelict_age_"))
    ]
    aggregation = dict.fromkeys(columns, "sum")
    aggregation["dt_s"] = "first"
    return data.groupby("time_s").agg(aggregation)


def plot_population(ax, history):
    """Plot active satellites, derelict satellites, and debris on ax."""
    years = history.index / SECONDS_PER_YEAR
    for column, label in (
        ("active_count", "Active satellites"),
        ("derelict_count", "Derelict satellites"),
        ("debris_count", "Debris"),
    ):
        ax.plot(years, history[column], label=label)
    ax.set(title="Population", ylabel="Objects", xlabel="Simulation time (years)")
    ax.set_yscale("symlog", linthresh=1)
    ax.legend()
    ax.grid(alpha=0.3)


def plot_cumulative_collisions(ax, history):
    """Plot the total collision count over simulation time on ax."""
    years = history.index / SECONDS_PER_YEAR
    ax.step(years, history["collision_events"].cumsum(), where="post")
    ax.set(
        title="Cumulative collisions",
        ylabel="Collision events",
        xlabel="Simulation time (years)",
    )
    ax.grid(alpha=0.3)


def plot_debris_populations(ax, history):
    """Plot each debris size bin separately, including the smallest population."""
    years = history.index / SECONDS_PER_YEAR
    previous_counts = 0
    lower_label = None
    for column in history:
        if column.startswith("debris_under_"):
            upper = float(column.removeprefix("debris_under_").removesuffix("_m"))
            upper_label = f"{upper * 100:g} cm" if upper < 1 else f"{upper:g} m"
            label = (
                f"{lower_label} to {upper_label}"
                if lower_label is not None
                else f"Under {upper_label}"
            )
            counts = history[column] - previous_counts
            ax.plot(years, counts, label=label)
            previous_counts = history[column]
            lower_label = upper_label
    ax.set(
        title="Debris populations by size",
        ylabel="Debris objects",
        xlabel="Simulation time (years)",
    )
    ax.set_yscale("symlog", linthresh=1)
    ax.legend()
    ax.grid(alpha=0.3)


def plot_collision_rate(ax, history):
    """Plot collisions per simulation year on ax."""
    years = history.index / SECONDS_PER_YEAR
    # Normalize by timestep length so changing dt does not inflate this plot.
    collision_rate = history["collision_events"] / history["dt_s"] * SECONDS_PER_YEAR
    ax.plot(years, collision_rate)
    ax.set(
        title="Collision activity",
        ylabel="Collisions per simulation year",
        xlabel="Simulation time (years)",
    )
    ax.grid(alpha=0.3)


def plot_timestep(ax, history):
    """Plot timestep length on ax, excluding the initial and final steps."""
    years = history.index / SECONDS_PER_YEAR
    ax.plot(years[1:-1], history["dt_s"].iloc[1:-1] / 86400)
    ax.set(
        title="Adaptive timestep",
        ylabel="Step length (days)",
        xlabel="Simulation time (years)",
    )
    ax.set_yscale("log")
    ax.grid(alpha=0.3)


def plot_simulation_progress(recorder, *, show=True):
    """Save the standard four plots beside the recorder's CSV and return the figure."""
    history = load_history(recorder)
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True, layout="constrained")
    fig.suptitle("Simulation progress")
    plot_population(axes[0, 0], history)
    plot_cumulative_collisions(axes[0, 1], history)
    plot_collision_rate(axes[1, 0], history)
    plot_debris_populations(axes[1, 1], history)

    plot_path = recorder.output_path.with_name("simulation_progress.png")
    fig.savefig(plot_path, dpi=160)
    print(f"Saved plot to {plot_path}")
    if show:
        plt.show()
    return fig
