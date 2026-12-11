#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import importlib.util
import os
import sys

import requests

# Step 1: Import modules (the SDK file contains a dot, load it via importlib)
_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)
_spec = importlib.util.spec_from_file_location("cemis_sdk", os.path.join(_here, "cemis.sdk.py"))
_sdk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sdk)

DaaS = _sdk.DaaS
CaaS = _sdk.CaaS
City = DaaS.Dataset.City
contract = DaaS.Chain.contract
from utils import normalize, aggregate


def road_transportation_emission_modeling(city_name, year):
    try:
        # Step 2: Load city activity data through DaaS
        department = "transportation"
        city = City().load_data(city_name, year)

        # Step 3: Compute emission factors (MOVES)
        EF = CaaS.MOVES().calc(city.vehicle.vpop, city.vehicle.age, city.vehicle.vmt,
                               city.vehicle.road, city.vehicle.fuel,
                               city.traffic.speed, city.met)

        # Step 4: Estimate emissions
        # MOVES factors are keyed by vehicle class code ('11MC', '42HB', ...)
        factors = {str(code): float(value) for code, value in EF.items()}
        flow = {(record['vehicle_type'], record['road']): float(record['flow_veh_per_hour'])
                for record in city.traffic.flow}

        def factor_for(vehicle_type):
            matches = [value for code, value in factors.items() if code.startswith(str(vehicle_type))]
            return matches[0] if matches else 0.0

        CE = {key: factor_for(key[0]) * value for key, value in flow.items()}

        # Step 5: Normalize, Aggregate and Record outputs to blockchain
        by_type = {}
        for (vehicle_type, _road), vehicles in flow.items():
            by_type[str(vehicle_type)] = by_type.get(str(vehicle_type), 0.0) + vehicles
        AD_out = normalize(by_type, by='vehicle.type')
        EF_out = normalize(factors, by='class')
        CE_out = aggregate(CE, by=[1])  # sum the hourly emissions of each road

        in_id = contract.pullTransaction("recordInput", [city_name, department, year, city.vehicle.vpop, city.traffic.speed, {'temperature': city.met.temperature}])
        ad_id = contract.pullTransaction("createActivity", [in_id, AD_out])
        ef_id = contract.pullTransaction("createFactor", [in_id, EF_out])
        ce_id = contract.pullTransaction("createEmission", [in_id, ad_id, ef_id, CE_out])
        print(f"Input ID: {in_id}, Activity ID: {ad_id}, Factor ID: {ef_id}, Emission ID: {ce_id}")

        contract.commitTransaction()

        # Step 6: Return results
        print("Emission Factors:", EF_out)
        print("Aggregated Emissions:", CE_out)
        return EF_out, CE_out
    except requests.exceptions.ConnectionError as e:
        print(f"Remote HTTP access failed: {e}")
        return None, None
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 401 or e.response.status_code == 403:
            print(f"Authorization failed: {e}")
        else:
            print(f"HTTP error: {e}")
        return None, None
    except requests.exceptions.RequestException as e:
        print(f"Remote HTTP access failed: {e}")
        return None, None
    except Exception as e:
        print(f"Unexpected error occurred: {e}")
        return None, None


def run_sector_calculation(sector, params=None, timeout=1800):
    """
    Submit a real sector emission calculation through CaaS and wait for it.

    Args:
        sector (str): Sector name (power, heating, aviation, roads, grid, ...)
        params (dict, optional): Overrides of default input/output parameters
        timeout (int): Maximum wait time in seconds

    Returns:
        dict: Final task record
    """
    calc = CaaS.Calc()
    task_id = calc.run(sector, params)
    print(f"[{sector}] task submitted: {task_id}")
    task = calc.wait(task_id, timeout=timeout)
    print(f"[{sector}] final status: {task.get('status')}, exit code: {task.get('exit_code')}")
    if task.get('status') == 'completed':
        print(f"[{sector}] results: {task.get('result_paths')}")
    else:
        print(f"[{sector}] log tail:\n{task.get('tail_log', '')}")
    return task


if __name__ == '__main__':
    road_transportation_emission_modeling("beijing", 2020)

    # List available datasets and sectors, then run one real calculation
    dataset_api = DaaS.Dataset()
    datasets = dataset_api.list_datasets()
    print(f"Registered datasets: {len(datasets)}")

    calc = CaaS.Calc()
    print(f"Supported sectors: {sorted(calc.sectors().keys())}")

    run_sector_calculation("power", timeout=300)
