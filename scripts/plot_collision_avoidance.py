"""Plot collision_opt's MOCAT avoidance assumptions versus secondary diameter.

Source: https://arxiv.org/html/2408.15025v1 (Eq. 2 and Section 4.2).
Run: .venv/bin/python scripts/plot_collision_avoidance.py
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from tools.reference.config import collision_config_opt
from tools.reference.collision_opt import CollisionModule

output = Path(__file__).resolve().parents[1] / "results/environment_inputs"
output.mkdir(parents=True, exist_ok=True)
module = CollisionModule(collision_config_opt)
sizes = np.geomspace(0.001, 10, 201)
smooth_sizes = np.geomspace(sizes[0], sizes[-1], 3000)
rows = {"secondary_diameter_m": sizes}
fig, ax = plt.subplots(figsize=(9, 5.5), layout="constrained")
for population, color, width, style in (
    ("active", "#228833", 2, "-"),
    ("derelict", "#ee7733", 4, "-"),
    ("debris", "#0077bb", 2, "--"),
):
    probability = np.broadcast_to(
        module.avoidance_probability("active", population, 1.0, sizes / 2),
        sizes.shape,
    )
    rows[f"active_{population}_avoidance_probability"] = probability
    ax.plot(
        smooth_sizes,
        100 * np.interp(np.log10(smooth_sizes), np.log10(sizes), probability),
        color=color,
        linewidth=width,
        linestyle=style,
        label=f"Active–{population}",
    )
ax.set(
    xscale="log",
    xlim=(sizes[0], sizes[-1]),
    ylim=(-3, 106),
    xlabel="Secondary equivalent diameter (m)",
    ylabel="Collision avoidance probability (%)",
    title="MOCAT avoidance assumptions used by collision_opt",
)
ax.set_xticks([0.001, 0.01, 0.1, 0.6, 1, 10])
ax.set_xticklabels(["0.001", "0.01", "0.1", "0.6", "1", "10"])
ax.axvline(0.6, color="0.6", linestyle=":", linewidth=1)
ax.text(
    0.002,
    43,
    "Derelict and debris curves coincide.\nMidpoint: 0.3 m radius = 0.6 m diameter.",
)
ax.legend(loc="center left", bbox_to_anchor=(0.01, 0.72))
ax.grid(alpha=0.2)
fig.suptitle(
    "Jang & Linares (2024), Eq. 2 and §4.2 · Assumptions, not measured success rates",
    fontsize=10,
)
fig.savefig(output / "collision_avoidance.png", dpi=180)
pd.DataFrame(rows).to_csv(output / "collision_avoidance.csv", index=False)
print(output / "collision_avoidance.png")
