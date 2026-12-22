"""Standalone native pySSEM reference, with explicit population-model differences.

Uses the pinned pySSEM circular collision/PMD/drag equations. The adapter supplies
project inputs and integrates those equations separately from the stochastic
controller. No research output or installed dependency is edited.
"""

import hashlib
import importlib
import inspect
import json
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.integrate import solve_ivp
from scipy.sparse import lil_matrix
from scipy.special import expit

from tools.sourcesink.projections import LaunchProjection

ROOT = Path(__file__).resolve().parents[3]
YEAR = 365.25 * 86400
PINNED_VERSION = "0.1.dev465"
CORE_FIELDS = (
    "initial_state_path",
    "initial_state_interpreter_module",
    "reference_date",
    "initial_debris_population_path",
    "shell_edges_m",
    "age_edges",
    "length_edges_m",
    "area_to_mass_edges_m2_per_kg",
    "satellite_properties",
    "relative_speed_m_s",
    "atmospheric_density_kg_m3",
    "earth_radius_m",
    "shell_volumes_m3",
    "debris_area_m2",
    "debris_mass_kg",
)
COLLISION_FIELDS = (
    "active_active",
    "active_derelict",
    "active_debris",
    "derelict_derelict",
    "derelict_debris",
    "debris_debris",
    "active_active_avoidance",
    "active_inactive_avoidance",
)
FRAGMENT_FIELDS = (
    "catastrophic_threshold_JperKg",
    "fragment_coefficient",
    "mass_exponent",
    "length_exponent",
    "size_dependent_disabling",
    "enforce_mass_conservation",
)


def plain(value):
    return json.loads(json.dumps(value, default=lambda x: x.tolist()))


def digest(value):
    return hashlib.sha256(json.dumps(plain(value), sort_keys=True).encode()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(plain(value), indent=2, allow_nan=False) + "\n")


def public_config(module):
    return plain(
        {
            k: v
            for k, v in vars(importlib.import_module(module)).items()
            if not k.startswith("_") and not inspect.ismodule(v) and not callable(v)
        }
    )


def current_metadata(scenario, growth_years, nfl_years, pmd):
    """Capture current inputs when generating a reference before research runs."""
    source = public_config(f"tools.sourcesink.config.{scenario}_config")
    source["pmd_compliance_fraction"] = pmd
    return dict(
        scenario=scenario,
        growth_years=growth_years,
        nfl_years=nfl_years,
        pmd=pmd,
        core_config=public_config("tools.core.config.full_config"),
        growth_config=source,
        collision_config=public_config("tools.collision.config.full_config"),
        fragmentation_config=public_config("tools.fragmentation.config.full_config"),
        atmosphere_config=public_config("tools.atmosphere.config.default_config"),
        sha256={
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in [
                *sorted((ROOT / "data/raw").rglob("*.csv")),
                *sorted((ROOT / "src/tools/data_import").glob("*.py")),
                ROOT / "src/tools/sourcesink/projections.py",
            ]
        },
    )


def physical_key(metadata):
    """Seeds and stochastic integration controls do not create new references."""
    return digest(
        {
            "scenario": metadata["scenario"],
            "growth_years": metadata["growth_years"],
            "nfl_years": metadata["nfl_years"],
            "pmd": metadata["pmd"],
            "core": {
                k: metadata["core_config"][k]
                for k in CORE_FIELDS
                if k in metadata["core_config"]
            },
            "source": metadata["growth_config"],
            "collision": {
                k: metadata["collision_config"].get(k) for k in COLLISION_FIELDS
            },
            "fragmentation": {
                k: metadata["fragmentation_config"].get(k) for k in FRAGMENT_FIELDS
            },
            "atmosphere": metadata["atmosphere_config"],
        }
    )


def collect_scenarios(suites):
    """Read completed cases; keep numerical variants as separate ensembles."""
    groups = {}
    seen = set()
    for suite in suites:
        suite = Path(suite).resolve()
        if suite.is_file():
            suite = suite.parent
        if not (suite / "suite.json").is_file():
            raise ValueError(f"Not an experiment suite: {suite}")
        for path in sorted(suite.glob("*/metadata.json")):
            if path in seen:
                continue
            seen.add(path)
            metadata = json.loads(path.read_text())
            if metadata.get("status") != "complete":
                continue
            key = physical_key(metadata)
            group = groups.setdefault(key, dict(metadata=metadata, cases=[]))
            group["cases"].append(dict(path=str(path.parent), metadata=metadata))
            summary = path.parent / "summary.json"
            if summary.exists():
                observations = json.loads(summary.read_text())
                if isinstance(observations, dict):
                    observations = [observations]
                endpoints = group.setdefault("endpoints", set())
                endpoints.update(item["end_year"] for item in observations)
    if not groups:
        raise ValueError("No completed experiment cases found in the supplied suites.")
    return groups


def matrix_scenarios(suites):
    groups = {}
    for suite in suites:
        models = {
            "growth": ("linear",),
            "no_launch": ("none",),
            "launch_models": ("constant", "moderate", "high"),
        }[suite]
        for model in models:
            for growth in (0,) if model == "none" else (30, 50):
                for pmd in (0.9, 0.95, 0.99):
                    metadata = current_metadata(
                        model, growth, 150 if model == "none" else 100, pmd
                    )
                    groups[physical_key(metadata)] = dict(metadata=metadata, cases=[])
    return groups


def validate_inputs(metadata):
    """Fail if reconstruction would silently use changed initialization inputs."""
    for name, expected in metadata.get("sha256", {}).items():
        if (
            name.startswith(("data/raw/", "src/tools/data_import/"))
            or name == "src/tools/sourcesink/projections.py"
        ):
            path = ROOT / name
            if (
                not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != expected
            ):
                raise ValueError(f"Saved initialization input changed: {name}")
    core = metadata["core_config"]
    if metadata["growth_years"] < 0 or metadata["nfl_years"] <= 0:
        raise ValueError(
            "Growth duration must be nonnegative and NFL duration positive."
        )
    if metadata["pmd"] != metadata["growth_config"]["pmd_compliance_fraction"]:
        raise ValueError("Scenario PMD differs from its saved source configuration.")
    for name in ("active_active_avoidance", "active_inactive_avoidance"):
        if (
            not 0
            <= metadata["collision_config"].get(
                name, 1 if name == "active_active_avoidance" else 0.99
            )
            <= 1
        ):
            raise ValueError(f"{name} must be a probability.")
    if not np.allclose(core["relative_speed_m_s"], 10000, rtol=0, atol=1e-9):
        raise ValueError("The pinned native circular breakup model assumes 10 km/s.")
    edges = np.asarray(core["shell_edges_m"], dtype=float)
    if not np.allclose(np.diff(edges), np.diff(edges)[0]):
        raise ValueError("Native pySSEM requires uniform altitude shells.")
    lifetime = metadata["growth_config"].get("operational_lifetime_years")
    if lifetime is not None and lifetime <= 0:
        raise ValueError("Operational lifetime must be positive or None.")
    for key, expected in (
        ("catastrophic_threshold_JperKg", 40000),
        ("fragment_coefficient", 0.1),
        ("mass_exponent", 0.75),
        ("length_exponent", -1.71),
    ):
        value = metadata["fragmentation_config"].get(key, expected)
        if value != expected:
            raise ValueError(
                f"Native pySSEM cannot match the nonstandard {key}={value}."
            )


def load_initial(metadata):
    validate_inputs(metadata)
    config = metadata["core_config"]
    grid = {
        k: np.asarray(config[k])
        for k in (
            "shell_edges_m",
            "age_edges",
            "length_edges_m",
            "area_to_mass_edges_m2_per_kg",
        )
    }
    interpreter = importlib.import_module(config["initial_state_interpreter_module"])
    initial = interpreter.read_satcat(
        ROOT / config["initial_state_path"],
        reference_date=config["reference_date"],
        **grid,
    )
    if "initial_debris_population_path" in config:
        from tools.data_import.population_interpreter import read_debris

        initial["debris_counts"], initial["debris_total_mass_kg"] = read_debris(
            ROOT / config["initial_debris_population_path"],
            grid["shell_edges_m"],
            grid["length_edges_m"],
            grid["area_to_mass_edges_m2_per_kg"],
        )
    return initial


def species_inputs(metadata, initial, minimum_length):
    """Map populated joint cells onto native mass species, retaining total counts.

    A mass species can contain several lengths. Its area is their initial
    count-weighted mean. We consequently compare aggregate inactive counts,
    never advertise native mass bins as measured length or intactness classes.
    """
    core = metadata["core_config"]
    lengths = np.asarray(core["length_edges_m"])
    if minimum_length not in lengths[:-1]:
        raise ValueError("Minimum length must be a saved length-bin lower edge.")
    counts = np.array(initial["debris_counts"], dtype=float)
    counts[:, lengths[:-1] < minimum_length, :] = 0
    masses = np.broadcast_to(
        np.asarray(initial.get("debris_species_mass_kg", core["debris_mass_kg"])),
        counts.shape,
    ).copy()
    if "debris_total_mass_kg" in initial and "debris_species_mass_kg" not in initial:
        np.divide(initial["debris_total_mass_kg"], counts, out=masses, where=counts > 0)
    area = np.broadcast_to(
        np.asarray(core["debris_area_m2"])[None, :, None], counts.shape
    )
    # Round only for grouping numerically equal representative masses.
    occupied = counts > 0
    mass_keys = np.round(np.log10(masses[occupied]), 12)
    unique = np.unique(mass_keys)
    if not len(unique) or len(unique) > 32:
        raise ValueError("Expected 1–32 populated reference mass classes.")
    specifications, populations = [], {}
    defaults = dict(
        Cd=2.2,
        active=False,
        maneuverable=False,
        trackable=False,
        Pm=0,
        alpha=1,
        alpha_active=1,
        RBflag=0,
        drag_effected=True,
        pmd_func="pmd_func_derelict",
        drag_func="drag_func_exp",
        launch_func="launch_func_null",
    )
    all_keys = np.round(np.log10(masses), 12)
    for index, key in enumerate(unique):
        selected = occupied & (all_keys == key)
        n = np.where(selected, counts, 0)
        total = n.sum()
        mass = float((n * masses).sum() / total)
        a = float((n * area).sum() / total)
        name = f"F{index}"
        specifications.append(
            dict(
                defaults,
                sym_name=name,
                mass=mass,
                A=a,
                radius=float(np.sqrt(a / np.pi)),
            )
        )
        populations[name] = n.sum(axis=(1, 2))
    sat = core["satellite_properties"]["active"]
    inactive = core["satellite_properties"]["derelict"]
    if sat != inactive:
        raise ValueError(
            "This adapter requires matching active/derelict reference properties."
        )
    if any(np.isclose(s["mass"], sat["mass_kg"], rtol=1e-10) for s in specifications):
        raise ValueError(
            "A fragment mass class coincides with the native PMD receiver mass."
        )
    lifetime = metadata["growth_config"].get("operational_lifetime_years")
    # Create the PMD receiver explicitly even when retirement is disabled.
    receiver = f"N_{float(sat['mass_kg'])}kg"
    specifications.append(
        dict(
            defaults,
            sym_name=receiver,
            mass=float(sat["mass_kg"]),
            A=sat["drag_area_m2"],
            radius=sat["collision_radius_m"],
            Cd=sat["drag_coefficient"],
            pmd_func="pmd_func_derelict" if lifetime else "pmd_func_none",
        )
    )
    specifications.insert(
        0,
        dict(
            defaults,
            sym_name="S",
            active=True,
            maneuverable=True,
            mass=float(sat["mass_kg"]),
            A=sat["drag_area_m2"],
            radius=sat["collision_radius_m"],
            Cd=sat["drag_coefficient"],
            deltat=lifetime or 1,
            Pm=metadata["pmd"],
            alpha=1,
            alpha_active=float(
                np.sqrt(
                    1 - metadata["collision_config"].get("active_active_avoidance", 1)
                )
            ),
            pmd_func="pmd_func_sat" if lifetime else "pmd_func_none",
        ),
    )
    populations["S"] = np.asarray(initial["active_counts"]).sum(axis=1)
    populations[receiver] = np.asarray(initial["derelict_counts"]).sum(axis=1)
    return specifications, populations, receiver


def annual_launch_rate(projection, year):
    if projection.scenario == "none":
        factor = 0.0
    elif projection.scenario == "constant" or projection.fractional_slope == 0:
        factor = 1.0
    elif projection.scenario == "linear":
        factor = 1 + projection.fractional_slope * year
    else:
        cap = {"moderate": 2.0, "high": 4.0}[projection.scenario]
        growth = projection.fractional_slope / (1 - 1 / cap)
        factor = cap * expit(growth * year - np.log(cap - 1))
    return projection.annual_shell_rates * factor


def chunked_area_to_mass(diameters, object_class, chunk_size=100_000):
    """Evaluate upstream's exact scalar parameter formulas with bounded workspace.

    The native supersampler repeats only 499 possible diameters. Resolve those
    parameters once per chunk, then perform the same two normal draws and native
    alpha-weighted formula. Chunking changes RNG draw order, not the intended law.
    """
    from pyssem.utils.collisions import NASA_SBM_Evolve as sbm

    parameters = (
        sbm.calculate_amsms_for_rocket_body
        if 4.5 < object_class < 8.5
        else sbm.calculate_amsms_not_rocket_body
    )
    output = np.empty(len(diameters))
    for start in range(0, len(output), chunk_size):
        stop = min(start + chunk_size, len(output))
        logd, inverse = np.unique(np.log10(diameters[start:stop]), return_inverse=True)
        values = np.asarray([parameters(d) for d in logd])
        alpha, mu1, sigma1, mu2, sigma2 = values[inverse].T
        n1 = mu1 + sigma1 * np.random.randn(stop - start)
        n2 = mu2 + sigma2 * np.random.randn(stop - start)
        output[start:stop] = 10 ** (alpha * n1 + (1 - alpha) * n2)
    return output


@contextmanager
def calibration_cache(directory, seed):
    """Reuse one native sampled breakup table across equivalent shells/scenarios.

    No spreading or variable collision speed is used. The circular upstream
    routine depends on pair properties and mass edges, not shell altitude. Cached
    histograms remove repeated calibration and are small; full fragment arrays
    are immediately released. All monkeypatches and NumPy RNG state are restored.
    """
    from pyssem.utils.collisions import NASA_SBM_Evolve as sbm
    from pyssem.utils.collisions import collisions

    directory.mkdir(parents=True, exist_ok=True)
    original_am = sbm.func_Am
    original_evolve = collisions.evolve_bins_circular
    implementation = digest(
        [
            version("pyssem"),
            inspect.getsource(original_evolve),
            inspect.getsource(original_am),
            inspect.getsource(chunked_area_to_mass),
            inspect.getsource(sbm.calculate_amsms_for_rocket_body),
            inspect.getsource(sbm.calculate_amsms_not_rocket_body),
        ]
    )
    memory = {}

    def cached(
        m1,
        m2,
        r1,
        r2,
        dv1,
        dv2,
        bin_c,
        bin_e,
        bin_w,
        lower,
        flag_or_sinks,
        sinks_or_flag=0,
        spreading=False,
        n_shells=0,
        radii=None,
    ):
        if spreading or len(bin_c) or len(bin_w):
            raise ValueError("Calibration cache supports circular mass-edge bins only.")
        # The pinned caller passes RBflag/source_sinks in the opposite order to
        # the callee's signature. Preserve its effective behavior, including the
        # A/M class selection, rather than silently repairing reference physics.
        native_flag = (
            sinks_or_flag if np.isscalar(sinks_or_flag) else "native_species_list"
        )
        key = digest(
            [implementation, seed, m1, m2, r1, r2, dv1, dv2, bin_e, lower, native_flag]
        )
        if key not in memory:
            path = directory / f"{key}.npz"
            if path.exists():
                with np.load(path, allow_pickle=False) as saved:
                    memory[key] = (saved["counts"].copy(), int(saved["catastrophic"]))
            else:
                state = np.random.get_state()
                np.random.seed(int(key[:8], 16))
                try:
                    result = original_evolve(
                        m1,
                        m2,
                        r1,
                        r2,
                        dv1,
                        dv2,
                        bin_c,
                        bin_e,
                        bin_w,
                        lower,
                        flag_or_sinks,
                        sinks_or_flag,
                        False,
                        n_shells,
                        radii,
                    )
                    # Upstream returns a bare zero histogram for empty clouds.
                    counts = np.asarray(
                        result[0] if isinstance(result, tuple) else result
                    )
                    catastrophic = int(result[1]) if isinstance(result, tuple) else 0
                    memory[key] = (counts.copy(), catastrophic)
                    del result
                finally:
                    np.random.set_state(state)
                np.savez_compressed(path, counts=counts, catastrophic=catastrophic)
        counts, catastrophic = memory[key]
        return counts, catastrophic, [], None, np.empty(0)

    sbm.func_Am = chunked_area_to_mass
    collisions.evolve_bins_circular = cached
    try:
        yield
    finally:
        sbm.func_Am = original_am
        collisions.evolve_bins_circular = original_evolve


def make_model(
    metadata, minimum_length, cache, calibration_seed, *, initial=None, start_year=0
):
    from pyssem.model import Model

    if version("pyssem") != PINNED_VERSION:
        raise RuntimeError(
            f"Adapter checked against pyssem=={PINNED_VERSION}; found {version('pyssem')}."
        )
    if initial is None:
        initial = load_initial(metadata)
    else:
        validate_inputs(metadata)
    definitions, populations, receiver = species_inputs(
        metadata, initial, minimum_length
    )
    core = metadata["core_config"]
    edges = np.asarray(core["shell_edges_m"], dtype=float)
    shells = len(edges) - 1
    duration = metadata["growth_years"] + metadata["nfl_years"] - start_year
    model = Model(
        start_date=(
            pd.Timestamp(core["reference_date"])
            + pd.Timedelta(days=start_year * 365.25)
        ).strftime("%m/%d/%Y"),
        simulation_duration=max(1, int(np.ceil(duration))),
        steps=2,
        min_altitude=int(edges[0] / 1000),
        max_altitude=int(edges[-1] / 1000),
        n_shells=shells,
        launch_function="Constant",
        integrator="BDF",
        density_model="static_exp_dens_func",
        LC=minimum_length,
        v_imp=10.0,
        fragment_spreading=False,
        parallel_processing=False,
        baseline=True,
    )
    props = model.scenario_properties

    # Native initialization downloads unrelated SEP traffic. Supply our own data
    # through this instance's initialization hook instead.
    def initialize(baseline=False, launch_file=None):
        props.x0 = pd.DataFrame(
            {name: populations[name] for name in props.species_names}
        )

    props.initial_pop_and_launch = initialize
    props.v_imp_all = np.full(shells, 10.0)
    props.re = core["earth_radius_m"] / 1000
    props.R0 = core["earth_radius_m"] + edges
    props.V = np.asarray(core["shell_volumes_m3"])
    density = np.r_[core["atmospheric_density_kg_m3"], 0.0]
    props.density_model = lambda t, h, species, scenario: density.copy()
    with calibration_cache(cache, calibration_seed):
        model.configure_species(definitions)
    if metadata["growth_config"].get("operational_lifetime_years") is None:
        # Native pairing installs a derelict PMD inflow even for an active
        # pmd_func_none. An explicitly disabled mission lifetime has no inflow.
        for species in props.species["debris"]:
            species.pmd_linked_species = []
    # Apply the project's size-dependent avoidance to native collision equations.
    # Native alpha=1 made inactive encounters unsuppressed during construction.
    collision = metadata["collision_config"]
    for pair in props.collision_pairs:
        first, second = pair.species1, pair.species2
        if first.active and second.active:
            # Native alpha_active is the square root of the desired pair factor.
            factor = 1.0
        elif first.active or second.active:
            other = second if first.active else first
            avoidance = collision.get("active_inactive_avoidance", 0.99) * expit(
                25 * (other.radius - 0.3)
            )
            factor = 1 - avoidance
        else:
            factor = 1.0

        def category(species):
            return (
                "active"
                if species.active
                else ("derelict" if species.sym_name == receiver else "debris")
            )

        order = {"active": 0, "derelict": 1, "debris": 2}
        kinds = sorted((category(first), category(second)), key=order.get)
        if not collision.get("_".join(kinds), True):
            factor = 0.0
        pair.eqs *= float(factor)
        pair.gammas *= float(factor)
    props.build_model()
    source = metadata["growth_config"]
    projection = LaunchProjection.from_satcat(
        ROOT / source["launch_history_path"],
        edges,
        source["launch_history_years"],
        metadata["scenario"],
    )
    return model, projection, receiver, definitions


def integration_grid(end, cutoff, interval, endpoints=()):
    if end <= 0 or interval <= 0:
        raise ValueError("Duration and output interval must be positive.")
    if not 0 <= cutoff <= end or any(not 0 <= point <= end for point in endpoints):
        raise ValueError(
            "Cutoff and observation endpoints must lie within the horizon."
        )
    extra = [0, cutoff, end, *endpoints]
    extra += [max(cutoff, point - 50) for point in [end, *endpoints]]
    return np.unique(np.r_[np.arange(0, end, interval), extra])


def integrate_model(model, projection, times, cutoff, rtol=1e-6, atol=1e-6):
    """Solve native equations, splitting exactly at launch cessation."""
    props = model.scenario_properties
    shells, species = props.n_shells, props.species_length
    y = props.x0.T.to_numpy().ravel()
    active_index = props.species_names.index("S")
    active_slice = slice(active_index * shells, (active_index + 1) * shells)
    sparsity = lil_matrix((len(y), len(y)), dtype=int)
    for row in range(len(y)):
        shell = row % shells
        sparsity[row, np.arange(species) * shells + shell] = 1
        if shell + 1 < shells:
            sparsity[row, row + 1] = 1
    values = [y[:, None]]
    boundaries = sorted(set((0.0, float(cutoff), float(times[-1]))))
    for start, end in zip(boundaries, boundaries[1:]):
        selected = times[(times > start) & (times <= end)]
        launching = start < cutoff

        def rhs(t, population):
            result = np.asarray(
                [eq(*population) for eq in props.equations], dtype=float
            )
            if launching:
                result[active_slice] += annual_launch_rate(projection, t)
            return result

        solution = solve_ivp(
            rhs,
            (start, end),
            y,
            method="BDF",
            t_eval=selected,
            rtol=rtol,
            atol=atol,
            max_step=min(1.0, end - start),
            jac_sparsity=sparsity.tocsr(),
        )
        if not solution.success:
            raise RuntimeError(
                f"pySSEM equations failed at year {solution.t[-1]}: {solution.message}"
            )
        if not np.all(np.isfinite(solution.y)) or solution.y.min() < -max(
            atol * 20, 1e-5
        ):
            raise RuntimeError(
                "Reference produced nonfinite or materially negative populations."
            )
        y = solution.y[:, -1]
        values.append(solution.y)
    return np.concatenate(values, axis=1).T.reshape(len(times), species, shells)


def save_reference(directory, model, values, times, receiver):
    props = model.scenario_properties
    names = props.species_names
    active = names.index("S")
    receiver_index = names.index(receiver)
    inactive_indices = [i for i in range(len(names)) if i != active]
    inactive = values[:, inactive_indices].sum(axis=1)
    data = {
        "year": np.repeat(times, props.n_shells),
        "shell": np.tile(np.arange(props.n_shells), len(times)),
        "altitude_lower_km": np.tile(props.R0_km[:-1], len(times)),
        "altitude_upper_km": np.tile(props.R0_km[1:], len(times)),
        "active_count": values[:, active].ravel(),
        "inactive_count": inactive.ravel(),
        "pmd_receiver_count": values[:, receiver_index].ravel(),
    }
    for index, name in enumerate(names):
        data[f"species_{name}"] = values[:, index].ravel()
    pd.DataFrame(data).to_csv(directory / "simulation.csv", index=False)
    environment = pd.DataFrame(
        dict(
            year=times,
            active_count=values[:, active].sum(axis=1),
            inactive_count=inactive.sum(axis=1),
            total_count=values.sum(axis=(1, 2)),
        )
    )
    environment.to_csv(directory / "environment.csv", index=False)
    species = [s for group in props.species.values() for s in group]
    write_json(
        directory / "species.json",
        [
            dict(
                name=s.sym_name,
                mass_kg=s.mass,
                mass_lower_kg=s.mass_lb,
                mass_upper_kg=s.mass_ub,
                collision_radius_m=s.radius,
                drag_area_m2=s.A,
                active=s.active,
                pmd_receiver=s.sym_name == receiver,
            )
            for s in species
        ],
    )
    return environment


def run_reference(
    group,
    directory,
    cache,
    minimum_length=0.001,
    calibration_seed=731,
    interval=1 / 12,
    rtol=1e-6,
    atol=1e-6,
    *,
    initial=None,
    start_year=0.0,
    initialization=None,
):
    metadata = group["metadata"]
    if start_year and initial is None:
        raise ValueError("A shifted reference requires an explicit initial population")
    if not 0 <= start_year < metadata["growth_years"] + metadata["nfl_years"]:
        raise ValueError("Reference start must be within the experiment horizon")
    directory.mkdir()
    inputs = dict(
        status="running",
        physical_key=physical_key(metadata),
        pyssem_version=version("pyssem"),
        minimum_length_m=minimum_length,
        calibration_seed=calibration_seed,
        output_interval_years=interval,
        solver=dict(method="BDF", rtol=rtol, atol=atol, max_step_years=1),
        source_metadata=metadata,
        source_cases=[case["path"] for case in group["cases"]],
        comparison_start_year=start_year,
        initialization=initialization or {"protocol": "original_initial_environment"},
        adapter_sha256={
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in [
                *sorted(Path(__file__).parent.glob("*.py")),
                ROOT / "scripts/experiments/run_pyssem.py",
            ]
        },
        assumptions=[
            "Native pySSEM circular PMD, collision losses, self-pair convention, and mass-binned breakup yields.",
            "Continuous exponential retirement; saved satellite ages are collapsed.",
            "All inactive objects are compared together: the PMD receiver also receives collision fragments.",
            "Mass classes merge lengths/A-to-M; count-weighted initial areas are fixed thereafter.",
            "Native circular breakup uses its own A/M formula and no project crater mass correction or disabling law.",
            "Pinned upstream RBflag/source_sinks argument order and its effective A/M class selection are retained.",
            "Saved shell volumes, 10 km/s encounter speed, drag densities and size-dependent avoidance are supplied.",
            "Native drag uses boundary radii with the saved midpoint density for each outgoing shell flux.",
            "Breakup supersampling remains native SS=20; workspace is chunked and one seeded table is shared by equivalent shells.",
            "Calibration seed uncertainty is separate from stochastic realization seeds.",
            "Cutoffs above the project's minimum omit smaller initial debris and its future interactions.",
            "ODE trajectories are references for trends, not exact stochastic ensemble means or cascade probabilities.",
        ],
    )
    write_json(directory / "metadata.json", inputs)
    started = perf_counter()
    try:
        model, projection, receiver, definitions = make_model(
            metadata,
            minimum_length,
            cache,
            calibration_seed,
            initial=initial,
            start_year=start_year,
        )
        if initial is not None:
            np.savez_compressed(directory / "initial_population.npz", **initial)
            inputs["initial_population_sha256"] = hashlib.sha256(
                (directory / "initial_population.npz").read_bytes()
            ).hexdigest()
        cutoff = max(0, metadata["growth_years"] - start_year)
        if cutoff == 0:
            projection = LaunchProjection(
                np.zeros_like(projection.annual_shell_rates), 0, "none"
            )
        write_json(directory / "species_inputs.json", definitions)
        write_json(
            directory / "launch_inputs.json",
            dict(
                annual_shell_rates=projection.annual_shell_rates,
                fractional_slope=projection.fractional_slope,
                scenario=projection.scenario,
                cutoff_year=metadata["growth_years"],
                integration_start_year=start_year,
                relative_cutoff_year=cutoff,
                launches_enabled=cutoff > 0,
            ),
        )
        end = metadata["growth_years"] + metadata["nfl_years"] - start_year
        times = integration_grid(
            end,
            cutoff,
            interval,
            sorted(
                point - start_year
                for point in group.get("endpoints", metadata.get("endpoints", ()))
                if point >= start_year
            ),
        )
        inputs["setup_wall_s"] = perf_counter() - started
        values = integrate_model(model, projection, times, cutoff, rtol, atol)
        environment = save_reference(
            directory, model, values, times + start_year, receiver
        )
        write_json(
            directory / "summary.json",
            dict(
                end_year=float(times[-1] + start_year),
                **environment.iloc[-1].to_dict(),
                wall_s=perf_counter() - started,
            ),
        )
    except Exception as error:
        inputs.update(
            status="failed",
            error=f"{type(error).__name__}: {error}",
            wall_s=perf_counter() - started,
        )
        write_json(directory / "metadata.json", inputs)
        raise
    inputs.update(status="complete", wall_s=perf_counter() - started)
    write_json(directory / "metadata.json", inputs)
    return environment
