#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

# Step 1: Import modules
from DaaS.Dataset import City
from CaaS import MOVES
from DaaS.Chain import contract
from utils import normalize, aggregate
import requests

def road_transportation_emission_modeling(city_name, year):
    try:
        # Step 2: 
        department = "transportation"
        city = City().load_data(city_name, year)

        # Step 3: Compute emission factors (MOVES)
        EF = MOVES().calc(city.vehicle.vpop, city.vehicle.age, city.vehicle.vmt, 
                   city.vehicle.road, city.vehicle.fuel, city.traffic.speed, city.met)
        
        # Step 4: Estimate emissions
        CE = {}
        for vehicle_type in city.vehicle.types:
            for road in city.traffic.roads:
                v = city.traffic.speed[vehicle_type, road]
                CE[(vehicle_type, road)] = EF[vehicle_type] * city.traffic.flow[vehicle_type, road]

        # Step 5: Normalize, Aggregate and Record outputs to blockchain
        AD_out = normalize(city.traffic.flow, by='vehicle.type')
        EF_out = normalize(EF, by='vehicle.type')
        CE_out = aggregate(CE, by=['road', 'time', 'vehicle.type'])

        in_id = contract.pullTransaction("recordInput", [city_name, department, year, city.vehicle, city.traffic, city.met])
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

if __name__ == '__main__':
    road_transportation_emission_modeling("beijing", 2020)