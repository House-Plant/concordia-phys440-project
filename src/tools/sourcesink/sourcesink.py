import numpy as np
import pandas as pd

# Defining shell properties. LEO goes from ~160km to 2000 km, but we'll start at 200 km for simplicity
shell_thickness = 50
shell_range = np.arange(200, 2001, 50)
shells = len(shell_range) - 1


def initialize_populations(celestrak_data="satcat.csv"):
    """
    Reads Celestrak satellite catalogue data and initializes altitude shells and their populations in LEO.

    Args:
        celestrak_data (str): the raw data file path of the CelesTrak satellite catalogue data

    Returns:
        populations (array of shape 2): organized orbital populations
    """
    df = pd.read_csv(celestrak_data)

    # Creating a zero-filled array to organize the objects
    populations = np.zeros((shells, 3), dtype=int)

    # Looping through every object in the csv file
    for index, object_info in df.iterrows():
        # Filtering out objects that have already burned up in Earth's atmosphere
        if pd.notna(object_info["DECAY_DATE"]):
            continue

        altitude = (
            object_info["APOGEE"] + object_info["PERIGEE"]
        ) / 2.0  # average altitude, in km

        # Filtering out objects whose altitudes are either missing (empty) or outside the 200-2000-km range
        if pd.isna(altitude) or altitude < 200 or altitude >= 2000:
            continue

        # Binning objects into shells (0 to 35) by their altitudes
        shell_index = int((altitude - 200) / shell_thickness)

        # Categorizing objects
        object_type = object_info["OBJECT_TYPE"]
        operational_status = object_info["OPS_STATUS_CODE"]

        if (
            object_type == "PAY" and operational_status in ["+", "P", "B", "S", "X"]
        ):  # + - operational; P - partially operational; B - backup/standby; S - spare; X - extended mission
            populations[shell_index, 0] += 1  # active satellites
        elif object_type == "PAY" or object_type == "R/B":
            populations[shell_index, 1] += (
                1  # derelict objects (e.g. dead satellite, rocket bodies)
            )
        else:
            populations[shell_index, 2] += 1  # large debris

    return populations


def launches_and_pmd(
    populations, years_dt, launch_rates, mean_op_lifetime, pmd_compliance_f, rng
):
    """
    Updates orbital populations after new satellite launches and post-mission disposal (PMD).

    Args:
        populations (array of shape 2): initial orbital populations
        years_dt (float): length of time step in years
        launch_rates (array of shape 1): annual satellite launch rate in satellites per year (for each shell)
        mean_op_lifetime (float): mean operational lifetime of a satellite in years
        pmd_compliance_f (float): fraction of retiring satellites that successfully deorbit
        rng: random number generator (numpy) used to sample launches, retiring of satellites and disposal outcomes

    Returns:
        populations (array of shape 2): updated orbital populations
    """
    # Looping through each altitude shell (36 total) for change in orbital populations
    for i in range(shells):
        # New satellite launches
        expected_launches = launch_rates[i] * years_dt
        new_launches = rng.poisson(expected_launches)
        populations[i, 0] += new_launches

        # Retiring satellites (i.e., reaching the end of its operational Lifetime)
        ret_probability = 1.0 - np.exp(-years_dt / mean_op_lifetime)
        ret_satellites = rng.binomial(n=populations[i, 0], p=ret_probability)
        populations[i, 0] -= ret_satellites

        # Successfulness of PMD
        PMD_success = rng.binomial(n=ret_satellites, p=pmd_compliance_f)
        PMD_failure = ret_satellites - PMD_success
        populations[i, 1] += PMD_failure

    return populations
