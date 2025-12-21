#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import requests
from typing import Dict, Any, Optional, Union
import pandas as pd
import config


class MOVES:
    """A class to interact with MOVES (Motor Vehicle Emission Simulator) functionality."""

    def __init__(self):
        """Initialize the MOVES client."""
        self.base_url = config.DATACENTER_REMOTE_HOST
        self.app_id = config.DATACENTER_APP_ID
        self.app_secret = config.DATACENTER_APP_SECRET
        
    def _get_headers(self) -> Dict[str, str]:
        """Get default headers for API requests.
        
        Returns:
            Dict[str, str]: Headers dictionary
        """
        return {
            'User-Agent': 'CEMIS-Client/1.0',
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.app_id}:{self.app_secret}'
        }
        
    def _get_url(self, path: str) -> str:
        """Construct full URL for API endpoint.
        
        Args:
            path (str): API endpoint path
            
        Returns:
            str: Full URL
        """
        return f"{self.base_url}{path}"


    def set_age_distribution_data(self, data: Union[Dict, pd.DataFrame],
                                   scenario_id: str) -> Dict[str, Any]:
        """Upload vehicle age distribution data.

        Args:
            data: Age distribution data to upload
            scenario_id (str): Scenario identifier

        Returns:
            Dict[str, Any]: API response
        """
        url = self._get_url('/api/moves/age-distribution')
        headers = self._get_headers()
        
        payload = {
            'scenario_id': scenario_id,
            'data': data if isinstance(data, dict) else data.to_dict('records')
        }
        
        response = requests.post(url, json=payload, headers=headers)
        
        if response.status_code == 200:
            return response.json()
        else:
            raise Exception(f"Failed to upload age distribution data: {response.status_code} - {response.text}")

    def set_road_vmt_data(self, data: Union[Dict, pd.DataFrame],
                           scenario_id: str) -> Dict[str, Any]:
        """Upload road VMT data.

        Args:
            data: Road VMT data to upload
            scenario_id (str): Scenario identifier

        Returns:
            Dict[str, Any]: API response
        """
        url = self._get_url('/api/moves/road-vmt')
        headers = self._get_headers()
        
        payload = {
            'scenario_id': scenario_id,
            'data': data if isinstance(data, dict) else data.to_dict('records')
        }
        
        response = requests.post(url, json=payload, headers=headers)
        
        if response.status_code == 200:
            return response.json()
        else:
            raise Exception(f"Failed to upload road VMT data: {response.status_code} - {response.text}")

    def run_moves(self, scenario_id: str, 
                 parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run MOVES model for a specific scenario.

        Args:
            scenario_id (str): Scenario identifier
            parameters (Dict[str, Any], optional): Additional parameters for the run

        Returns:
            Dict[str, Any]: API response with run status and job ID
        """
        url = self._get_url('/api/moves/run')
        headers = self._get_headers()
        
        payload = {
            'scenario_id': scenario_id,
            'parameters': parameters or {}
        }
        
        response = requests.post(url, json=payload, headers=headers)
        
        if response.status_code == 200:
            return response.json()
        else:
            raise Exception(f"Failed to run MOVES: {response.status_code} - {response.text}")

    def get_emission_factors(self, scenario_id: str, 
                           pollutant_types: Optional[list] = None) -> Dict[str, Any]:
        """Get emission factors for a specific scenario.

        Args:
            scenario_id (str): Scenario identifier
            pollutant_types (list, optional): List of pollutant types to retrieve

        Returns:
            Dict[str, Any]: Emission factors data
        """
        url = self._get_url('/api/moves/emission-factors')
        headers = self._get_headers()
        
        params = {
            'scenario_id': scenario_id
        }
        
        if pollutant_types:
            params['pollutant_types'] = ','.join(pollutant_types)
        
        response = requests.get(url, params=params, headers=headers)
        
        if response.status_code == 200:
            return response.json()
        else:
            raise Exception(f"Failed to get emission factors: {response.status_code} - {response.text}")