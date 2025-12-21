#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import time
import json
import uuid

from typing import Dict, Any, Optional, Union
import pandas as pd

from utils import CloudClient
import config

pending_transactions = []

# -----------------------------------------------------------------------------
class CloudClient:
    def __init__(self, remote_host: str = "", app_id: str = "", app_secret: str = ""):
        self.remote_host = remote_host
        self.app_id = app_id
        self.app_secret = app_secret
        self.access_token = None

    def authentication(self, app_id: str = "", app_secret: str = ""):
        self.app_id = app_id or self.app_id
        self.app_secret = app_secret or self.app_secret

        # 模拟获取访问令牌的过程
        self.access_token = "mock_access_token"

        pass

    def _get_url(self, path: str) -> str:
        return f"{self.remote_host.rstrip('/')}/{path.lstrip('/')}"

    def _get_headers(self) -> Dict[str, str]:
        """
        Generate HTTP headers for requests
        
        Returns:
            Dict[str, str]: Dictionary of HTTP headers
        """
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
            
        return headers

    def get(self, path: str, params: Optional[Dict[str, Any]] = None, timeout: int = 30) -> Dict[str, Any]:
        """
        Send GET request to the specified path
        
        Args:
            path (str): API endpoint path
            params (Optional[Dict[str, Any]]): Query parameters
            timeout (int): Request timeout in seconds
            
        Returns:
            Dict[str, Any]: Response data as dictionary
            
        Raises:
            Exception: If request fails
        """
        try:
            url = self._get_url(path)
            headers = self._get_headers()
            
            response = requests.get(url, headers=headers, params=params, timeout=timeout)
            
            if response.status_code == 200:
                return response.json()
            else:
                raise Exception(f"GET request failed: {response.status_code} - {response.text}")
        except Exception as e:
            raise Exception(f"Error sending GET request: {e}")

    def post(self, path: str, data: Optional[Dict[str, Any]] = None, timeout: int = 30) -> Dict[str, Any]:
        """
        Send POST request to the specified path
        
        Args:
            path (str): API endpoint path
            data (Optional[Dict[str, Any]]): JSON payload
            timeout (int): Request timeout in seconds
            
        Returns:
            Dict[str, Any]: Response data as dictionary
            
        Raises:
            Exception: If request fails
        """
        try:
            url = self._get_url(path)
            headers = self._get_headers()
            
            response = requests.post(url, headers=headers, json=data, timeout=timeout)
            
            if response.status_code == 200:
                return response.json()
            else:
                raise Exception(f"POST request failed: {response.status_code} - {response.text}")
        except Exception as e:
            raise Exception(f"Error sending POST request: {e}")

cloud = CloudClient(
    remote_host=config.DATACENTER_REMOTE_HOST,
)
cloud.authentication(
    app_id=config.DATACENTER_APP_ID,
    app_secret=config.DATACENTER_APP_SECRET,
)   

# -----------------------------------------------------------------------------
class DaaS:
    class Dataset:
        def __init__(self):
            pass
        
        class City:
            def __init__(self):
                self.vehicle = VehicleData()
                self.traffic = TrafficData()
                self.met = MeteorologicalData()

            def load_data(self, city_name: str, year: int = None):
                self.city_name = city_name
                self.vehicle.load(city_name, year)
                self.traffic.load(city_name, year)
                self.met.load(city_name, year)

    class Chain:
        class contract:
            @staticmethod
            def pullTransaction(transaction_type: str, data: list) -> str:
                """
                Queue a blockchain transaction
                
                Args:
                    transaction_type (str): Type of transaction
                    data (list): Transaction data
                    
                Returns:
                    str: Transaction ID
                """
                tx_id = str(uuid.uuid4())
                pending_transactions.append({
                    'tx_id': tx_id,
                    'transaction_type': transaction_type,
                    'data': data
                })
                print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Blockchain Transaction Queued - {transaction_type}: {json.dumps({'tx_id': tx_id, 'data': data}, indent=2, ensure_ascii=False)}")
                return tx_id
                
            @staticmethod
            def commitTransaction(trans_id: str = None):
                """
                Commit queued blockchain transaction(s) to the chain
                
                Args:
                    trans_id (str, optional): Specific transaction ID to commit.
                                            If None, commits all pending transactions.
                    
                Returns:
                    None
                """
                try:
                    if trans_id:
                        for transaction in pending_transactions:
                            if transaction['tx_id'] == trans_id:
                                cloud.post("/api/datacenter/chain/submitTransaction", transaction)
                                print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Blockchain Transaction Committed - {transaction['transaction_type']}: {json.dumps(transaction, indent=2, ensure_ascii=False)}")
                                pending_transactions.remove(transaction)
                                return
                        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Transaction {trans_id} not found")
                    else:
                        if pending_transactions:
                            print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Committing {len(pending_transactions)} transactions to blockchain:")
                            response = cloud.post("/api/datacenter/chain/submitTransaction", {'transactions': pending_transactions})
                            print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] API Response: {response}")
                            
                            for transaction in pending_transactions[:]:
                                print(f"  {transaction['transaction_type']}: {json.dumps(transaction, indent=2, ensure_ascii=False)}")
                            pending_transactions.clear()
                        else:
                            print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] No pending transactions to commit")
                except Exception as e:
                    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Failed to commit transactions to blockchain: {e}")

class VehicleData:
    def __init__(self):
        """
        Initialize VehicleData instance to store various vehicle-related datasets
        """
        self.vpop = {}
        self.age = {}
        self.vmt = {}
        self.road = {}
        self.fuel = {}
        self.types = [11, 21, 32, 41, 42, 52, 62]
        
    def load(self, city_name: str, year: int = None):
        """
        Load vehicle data for a specific city and year
        
        Args:
            city_name (str): Name of the city
            year (int, optional): Year of data to retrieve
            
        Returns:
            None
            
        Raises:
            Exception: If data loading fails
        """
        try:
            params = {}
            if city_name:
                params['city'] = city_name
            if year:
                params['year'] = year
                
            self.vpop = cloud.get(f"/api/datacenter/vehicles/population", params)
            self.age = cloud.get(f"/api/datacenter/vehicles/age_distribution", params)
            self.vmt = cloud.get(f"/api/datacenter/vehicles/vmt", params)
            self.fuel = cloud.get(f"/api/datacenter/vehicles/fuel_types", params)
                
        except Exception as e:
            print(f"Failed to load vehicle data: {e}")
            raise e 

class TrafficData:
    def __init__(self):
        """
        Initialize TrafficData instance to store traffic-related datasets
        """
        self.speed = {}
        self.flow = {}
        self.roads = ['road1', 'road2']
        
    def load(self, city_name: str, year: int = None):
        """
        Load traffic data for a specific city and year
        
        Args:
            city_name (str): Name of the city
            year (int, optional): Year of data to retrieve
            
        Returns:
            None
            
        Raises:
            Exception: If data loading fails
        """
        try:
            params = {}
            if city_name:
                params['city'] = city_name
            if year:
                params['year'] = year
                
            self.speed = cloud.get(f"/api/datacenter/traffic/speed", params)
            self.flow = cloud.get(f"/api/datacenter/traffic/flow", params)
                
        except Exception as e:
            print(f"Failed to load traffic data: {e}")
            raise e

class MeteorologicalData:
    def __init__(self):
        """
        Initialize MeteorologicalData instance to store weather-related datasets
        """
        self.temperature = []
        self.humidity = []
        self.pressure = []
        self.wind_speed = []

    def load(self, city_name: str, year: int = None):
        """
        Load meteorological data for a specific city and year
        
        Args:
            city_name (str): Name of the city
            year (int, optional): Year of data to retrieve
            
        Returns:
            None
            
        Raises:
            Exception: If data loading fails
        """
        try:
            params = {}
            if city_name:
                params['city'] = city_name
            if year:
                params['year'] = year
                
            city_data = cloud.get(f"/api/datacenter/met", params)
            if 'met' in city_data:
                self.temperature = city_data['met'].get('temperature')
                self.humidity = city_data['met'].get('humidity')
                self.pressure = city_data['met'].get('pressure')
                self.wind_speed = city_data['met'].get('wind_speed')
        except Exception as e:
            print(f"Failed to load meteorological data: {e}")
            raise e
        
# -----------------------------------------------------------------------------
class CaaS:
    def __init__(self):
        pass
    
    class MOVES:
        def __init__(self):
            """
            Initialize MOVES calculator
            """
            pass

        def calc(self, vpop, age, vmt, road, fuel, speed, met):
            """
            Calculate emission factors using MOVES model
            
            Args:
                vpop: Vehicle population data
                age: Age distribution data
                vmt: Vehicle miles traveled data
                road: Road type data
                fuel: Fuel type data
                speed: Speed data
                met: Meteorological data
                
            Returns:
                Dict[str, Any]: Emission factor calculation result
            """
            scenario_id = "default_scenario"

            self.set_age_distribution_data(age, scenario_id)
            self.set_road_vmt_data(vmt, scenario_id)

            self._run_moves(scenario_id)

            ef_result = self.get_emission_factors(
                scenario_id, vpop, age, vmt, road, fuel, met, speed
            )

            return ef_result

        def set_year(self, year: int) -> bool:
            """
            Set the year for calculations
            
            Args:
                year (int): Year to set
                
            Returns:
                bool: True if successful
                
            Raises:
                RuntimeError: If setting year fails
            """
            try:
                return True
            except Exception as e:
                raise RuntimeError(f"Failed to set year: {str(e)}")

        def set_age_distribution_data(
            self, data: Union[Dict, pd.DataFrame], scenario_id: str
        ) -> Dict[str, Any]:
            """
            Upload age distribution data for MOVES calculation
            
            Args:
                data (Union[Dict, pd.DataFrame]): Age distribution data
                scenario_id (str): Scenario identifier
                
            Returns:
                Dict[str, Any]: API response
                
            Raises:
                Exception: If upload fails
            """
            try:
                payload = {
                    "scenario_id": scenario_id,
                    "data": data if isinstance(data, dict) else data.to_dict("records"),
                }
                
                return cloud.post("/api/computing/moves/age-distribution", payload)
            except Exception as e:
                raise Exception(f"Failed to upload age distribution data: {str(e)}")

        def set_road_vmt_data(
            self, data: Union[Dict, pd.DataFrame], scenario_id: str
        ) -> Dict[str, Any]:
            """
            Upload road VMT (Vehicle Miles Traveled) data for MOVES calculation
            
            Args:
                data (Union[Dict, pd.DataFrame]): Road VMT data
                scenario_id (str): Scenario identifier
                
            Returns:
                Dict[str, Any]: API response
                
            Raises:
                Exception: If upload fails
            """
            try:
                payload = {
                    "scenario_id": scenario_id,
                    "data": data if isinstance(data, dict) else data.to_dict("records"),
                }
                
                return cloud.post("/api/computing/moves/road-vmt", payload)
            except Exception as e:
                raise Exception(f"Failed to upload road VMT data: {str(e)}")

        def get_emission_factors(
            self,
            scenario_id: str,
            vpop,
            age,
            vmt,
            road,
            fuel,
            met,
            speed,
            pollutant_types: Optional[list] = None,
        ) -> Dict[str, Any]:
            """
            Retrieve emission factors from MOVES calculation
            
            Args:
                scenario_id (str): Scenario identifier
                vpop: Vehicle population data
                age: Age distribution data
                vmt: Vehicle miles traveled data
                road: Road type data
                fuel: Fuel type data
                met: Meteorological data
                speed: Speed data
                pollutant_types (Optional[list]): List of pollutant types to retrieve
                
            Returns:
                Dict[str, Any]: Emission factors result
                
            Raises:
                Exception: If retrieval fails
            """
            try:
                params = {"scenario_id": scenario_id}

                if pollutant_types:
                    params["pollutant_types"] = ",".join(pollutant_types)
                params["vpop"] = vpop
                params["age"] = age
                params["vmt"] = vmt
                params["road"] = road
                params["fuel"] = fuel
                params["met"] = met
                params["speed"] = speed
                
                return cloud.get("/api/computing/moves/emission-factors", params)
            except Exception as e:
                raise Exception(f"Failed to get emission factors: {str(e)}")

        def _run_moves(
            self, scenario_id: str, parameters: Optional[Dict[str, Any]] = None
        ) -> Dict[str, Any]:
            """
            Execute MOVES model calculation
            
            Args:
                scenario_id (str): Scenario identifier
                parameters (Optional[Dict[str, Any]]): Additional parameters for calculation
                
            Returns:
                Dict[str, Any]: API response
                
            Raises:
                Exception: If execution fails
            """
            try:
                payload = {"scenario_id": scenario_id, "parameters": parameters or {}}
                return cloud.post("/api/computing/moves/run", payload)
            except Exception as e:
                raise Exception(f"Failed to run MOVES: {str(e)}")
