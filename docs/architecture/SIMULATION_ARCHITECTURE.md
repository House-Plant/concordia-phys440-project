# Simulation module architecture

Each physics module is an independently configured class. It receives its own
configuration file and the common configuration at construction, then modifies
the shared state through `step(state)`. Modules execute sequentially.
Collision and fragmentation code lives in `src/tools/collision/` and
`src/tools/fragmentation/`, respectively (`tools.collision` and
`tools.fragmentation` when imported).

**1. Global configuration**

- Contains shared run settings: simulation duration in seconds, satellite age-bin
  count, age-bin width in seconds, random seed, and initial-population data references.
- Defines shared shell geometry, age/length/area-to-mass bins, representative
  satellite properties, and prescribed relative collision velocities.
- Supplies consistent physical lookup tables used by multiple modules. Derived
  tables can be prepared once by initialization code.
- Is loaded by the framework and supplied to every module as the same read-only
  configuration/context object. 
- Specifically for global system configs. Settings specific to one model only belong
  in that module's configuration.

**2. Module configuration file**

- Contains that module's model selection, numerical settings, parameters, and
  model-specific input references.
- Has a format and structure owned by the module designer. The module loads and
  validates it; the controller only needs its path.
- May change without changing other modules, provided the public contract holds.
- Cannot silently override global definitions. Incompatible settings must cause
  an initialization error.

**3. Simulation state**

The `SimulationState` dataclass is constructed with keyword arguments. Its runtime
fields are:

| Attribute | Meaning |
| --- | --- |
| `time` | Elapsed simulation time in seconds. |
| `dt` | Current timestep duration in seconds, selected by the controller for this cycle. |
| `active_counts[S, A]` | Active-satellite counts by shell and age bin. |
| `derelict_counts[S, A]` | Intact inactive-satellite counts by shell and age bin. |
| `debris_counts[S, L, Q]` | Joint debris counts by shell, length, and area-to-mass bin. |
| `active_total_mass_kg[S, A]` | Total active-satellite mass in each shell and age bin. |
| `derelict_total_mass_kg[S, A]` | Total derelict-satellite mass in each shell and age bin. |
| `debris_total_mass_kg[S, L, Q]` | Total debris mass in each joint histogram cell. |
| `collisions_this_step` | Sparse collision tally mapping an unordered pair of entity references to an integer event count. |
| `random_streams` | Run-seeded collection of persistent component streams, accessed through `state.rng(component)`. |

Here `S`, `A`, `L`, and `Q` are the corresponding global grid sizes.
Entity references are `("active", shell, 0, 0)`, `("derelict", shell, 0, 0)`, or
`("debris", shell, length_bin, area_to_mass_bin)`. Collision keys are
`(first_entity, second_entity)`; both participants must occupy the same shell.
Each unordered pair is tallied once, and absent pairs have no recorded events.
Geometry and encounter speeds are recovered from shared definitions. State exposes
evolving entity total and mean masses separately from the reference object masses.
Satellite collision selection is age-independent. When applying removals or
disabling, select ages from the remaining age histogram without replacement.

Both satellite populations use the same fixed-width age bins. Age means age since
launch: active-to-derelict transitions and shell transfers preserve it. Age
progression advances both histograms by the number of age-bin intervals crossed
during the timestep. The configured shift width must match `age_edges`.

Counts are nonnegative integers, with parallel floating-point total-mass arrays.
If mass totals are omitted at construction, state initializes them from counts and
reference object masses. Histograms are the authoritative inventories; totals and
averages are derived. The current state also holds initialized shared
grids, prescribed physical inputs, and derived lookup tables; these remain fixed
during evolution. Model-specific configuration, recording history, and local
working arrays remain outside state. A temporary value belongs there only when
another module needs it, as with the collision handoff.

State methods provide access to runtime resources and population edits; physics
calculations remain in the modules. Population mutation methods in
`src/tools/core/state.py` cover additions/removals, age-preserving
shell transfers, active-to-derelict transitions, and age progression. Methods with
an optional `ages` argument use explicit age selections when supplied; otherwise,
satellite selection requires the calling component's random generator. Counts and
mass move together, using the same age selection. Removals use each cell's mean
object mass and return the removed masses. `add_entities(..., total_masses_kg=...)`
accepts one explicit batch mass per entry; omitted masses use the reference values.
Callers must supply physically consistent counts and masses, including zero mass
for zero-count cells. This bookkeeping does not supply breakup mass closure or
within-bin sampling; those remain module-level physics.

**4. Module instance and public interface**

```python
class ModelModule:
    def __init__(self, module_config_path, global_config):
        # Load own config; prepare private parameters, methods, and caches.
        ...

    def step(self, state) -> None:
        # Read the supplied state and apply this model's changes in place.
        ...
```

- Construction initializes the model, without receiving or modifying state.
- `step(state)` processes `[state.time, state.time + state.dt)`, using the
  controller-selected duration, which may change between cycles.
  It updates the supplied state in place through population methods, rather than
  returning a replacement state.
- The module may read any agreed state field, but writes only its assigned fields.
  It must not change the state schema, shared grids, or simulation clock.
- Private calculations, temporary buffers, and model-specific memory may remain
  internal when necessary or computationally efficient. Information needed downstream uses an agreed state field.
- All randomness must use the module's persistent generator from
  `state.rng(component)`, including sampling inside population methods. Pass that
  generator through their `random_generator` argument when required; modules must
  not create independently seeded generators or use global random functions.
  `RandomStreams` derives streams from the run seed and stable component IDs:
  `initialization`, `source_sink`, `collision`, `fragmentation`, and `atmosphere`.
  Extra draws in one stream do not advance another component's stream.

**5. Controller and initialization**

The controller loads global configuration, invokes external initialization code
to populate the common state/tables, and constructs each module once with its
own configuration path and the shared configuration. Initialization checks shared
array shapes and configuration compatibility. The controller owns timestep selection and determines the step length at runtime.

Each cycle follows this order:

1. Select a positive `state.dt` for this cycle, respecting the remaining simulation
   horizon, and clear the previous collision handoff after its consumers finish.
2. Source-sink: apply launches, age progression, mission completion, and disposal.
3. Collision sampling: write feasible collision tallies without removing bodies.
4. Fragmentation: consume those tallies once and update affected populations.
5. Atmospheric decay: update shell populations using local transfer buffers.
6. Controller: advance `state.time` by `state.dt`.
7. Recorder: observe the completed state and write results.

All physics steps refer to the same controller-selected interval. Retirement/removal
must update the active-age histogram; failed disposal and disabling without
destruction transfer the selected age counts to the derelict histogram. Shell
transfers preserve the age or physical-bin indices.
Age progression and retirement use elapsed time in seconds. Collision sampling
accounts for competing uses of the same population across pair types. Fragmentation owns collision removals and
reclassification, preventing duplicate updates.

**6. Recording module**

The recorder has its own configuration and can expose the same `step(state)`
interface, but treats simulation state as read-only. It owns saved snapshots,
statistics, and output files. Any additional transient measurements it needs are
captured where produced, without automatically becoming permanent state fields.

The CSV recorder's `record_interval_seconds` setting defaults to one twelfth of a
Julian year (2,629,800 simulated seconds), independently of the adaptive physics
timestep. It writes the first completed state at or beyond that interval since
the previous snapshot (or the first observed step's start), without interpolation
or forcing smaller physics steps. Set it to zero for explicit per-step output;
negative and nonfinite values are rejected before touching the output file.
Both standard and accelerated recorders use this implementation. The controller's
`run` and `run_debug` flush a shorter final interval through `finish(state)`;
manual stepping callers should also call `finish` when stopping.

Each CSV row describes one shell at `time_s`. Population and age/size histograms
and the tracked `active_total_mass_kg`, `derelict_total_mass_kg`, and
`debris_total_mass_kg` shell totals are endpoint snapshots;
`collision_events` sums **all** events since the previous
snapshot, and `dt_s` is that full recorded interval, including a shorter final
interval. Divide events by `dt_s` for a collision rate. Debris size columns are
cumulative counts below each upper edge, not independent bins. Shell altitudes,
volumes and the lowest debris length edge must be recovered from the run config;
they are not saved in this CSV. Snapshots omit area-to-mass histograms, mass
histograms and individual orbital elements, and are not restart checkpoints.

The recorder also accumulates `catastrophic_collision_events`,
`noncatastrophic_collision_events`, and `fragments_created` by shell over each
recorded interval. Classification comes directly from the fragmentation module's
processed-event tally (including compiled channels); skipped events are excluded
from the two classified counts. The original `collision_events` column remains
the collision sampler's full tally. Catastrophic counts include debris-on-debris
events, not only spacecraft destruction. If any step in an interval lacks fresh
fragmentation diagnostics, all three detail fields are blank to indicate unknown
values. Neither event times within an interval nor angular positions are recorded.

`catastrophic_active_collision_events` separately counts catastrophic events
involving at least one active satellite, once per event (not once per participant).
It is accumulated from the fragmentation handler's shell tally, including active
channels handed back by the compiled kernel; unmeasured intervals remain blank.

The offline orbital observatory is built with
`python -m tools.visualization.orbital_observatory --case CASE --telemetry REPLAY`.
When adding spatial telemetry through a replay, the renderer verifies exact
agreement with every original shell CSV field before using it. It groups adjacent
recorded intervals to keep the inline visualization below 1 MB, sums every event
count, and uses the last observed population in each group. Impact samples use
independent illustrative angular positions in their recorded shells, with at most
48 simultaneous samples and 8 per shell. Both all-catastrophic and active-only
filters use actual classified counts. Sampling and rendering run outside physics.
By default, the renderer selects the completed mainline growth case with the
largest increase in time-normalized collision rate between its first and last
ten-year windows. Smoke runs and numerical variants are excluded.

This document defines the intended contract.

## Implementation templates

Each module has a class scaffold and a Python configuration template:

| Module | Class file | Config file |
| --- | --- | --- |
| Source-sink | `src/tools/sourcesink/sourcesink.py` (`SourceSinkModule`) | `src/tools/sourcesink/config/default_config.py` |
| Collision | `src/tools/collision/collision.py` (`CollisionModule`) | `src/tools/collision/config/default_config.py` |
| Fragmentation | `src/tools/fragmentation/fragmentation.py` (`FragmentationModule`) | `src/tools/fragmentation/config/default_config.py` |
| Atmosphere | `src/tools/atmosphere/atmosphere.py` (`AtmosphereModule`) | `src/tools/atmosphere/config/default_config.py` |
| Recorder | `src/tools/recorder/recorder.py` (`RecorderModule`) | `src/tools/recorder/config/default_config.py` |

The classes are also importable from their packages, for example
`from tools.collision import CollisionModule`. Pass the path to a trusted Python
configuration file and the shared global configuration to the constructor.
Construction executes that file and reads its `config` dictionary, containing
`model`, `parameters`, and `input_paths`. These are starter conventions owned by
each module; designers can extend them as their models take shape. The templates
provide no calibrated physics defaults. Replace their TODOs, validate the chosen
settings against global definitions, and define input-path resolution in the module.

Every scaffold's `step(state)` raises `NotImplementedError` until implemented.
The comments describe its population ownership, random stream, and handoff rules.
These scaffolds follow the contract above; the controller and initializer still
need to be completed to construct them and call them in the specified order.
