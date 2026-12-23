# Collision counts in the 60 main paper trajectories

The collision-count target was 10^12 and the timestep cap was 62,500 s in all 60 archived trajectories. The main population figures use these exact trajectories. All saved late-window collision totals were independently reproduced from simulation.csv.

## What the numbers measure

The archived collision_events column accumulates events over each recorded output interval (usually about a month), not one integration step. For shell s and saved interval j, the reported equivalent count per 62,500 s is C_sj * 62500 / interval_duration_s. This is an interval-averaged rate expressed in timestep units. It is not an observed individual-step count or an exact individual-step maximum. Initial zero-duration rows are excluded.

For each interval, the busiest shell is selected using this rate. The typical value below is its duration-weighted median over the no-launch century, pooled over ten realizations per condition. The maximum column searches all saved intervals and shells, including the launch phase. The busiest shell can change with time. These numbers are not averages over the 36 shells.

| Launch years | PMD | Typical busiest-shell collisions per 62,500 s during no-launch phase | Largest saved-interval average, any phase |
|---|---|---:|---:|
| 30 | 90% | 1.33 | 9 |
| 30 | 95% | 0.302 | 9.4 |
| 30 | 99% | 0.093 | 7.28 |
| 50 | 90% | 263 | 3.93e+04 |
| 50 | 95% | 17.8 | 510 |
| 50 | 99% | 3.74 | 44.4 |

The largest saved-interval average was 39,256.496 events per 62,500 s in the 1100–1150 km shell, seed 42, 50 launch years, 90% PMD, in the interval ending at year 150. Individual-step peaks are unavailable in the archive and may be higher.

## Interpretation

The absolute collision target imposed no meaningful low-collision-per-step restriction in these experiments. Many collision events per step do not by themselves quantify numerical error: event rates, depletion fractions, and feedback between separately updated processes also matter. The timestep-refinement experiments independently demonstrate sensitivity of final millimetre-scale debris counts. This audit does not identify the precise source of that sensitivity or establish that every PMD scenario has the same numerical error.

## Files

- condition_collision_summary.csv: condition-level typical, 95th-percentile, end-of-run, and maximum interval-average rates.
- per_run_collision_summary.csv: all 60 individual runs, locations/times of peak interval rates, and collision-budget checks.
- recorded_interval_collision_rates.csv: per-interval busiest-shell and global rates.
- analyze_saved.py: reproducible audit using existing outputs; no simulations rerun or simulation machinery changed.
- validation.json: audit checks.
