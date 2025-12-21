#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import config
import subprocess
import os

from typing import Dict, Any, Optional, Union
from utils.mysql import MySQLUtil


class MOVES:
    """A class to interact with MOVES (Motor Vehicle Emission Simulator) functionality."""

    def __init__(self):
        """Initialize the MOVES client."""
        # Initialize database utilities
        self.factor_db_util = MySQLUtil(
            host=config.DB_HOST,
            port=config.DB_PORT,
            user=config.DB_USER,
            password=config.DB_PASSWORD,
            database=config.MOVES_FACTOR_DB
        )
        
        self.output_db_util = MySQLUtil(
            host=config.DB_HOST,
            port=config.DB_PORT,
            user=config.DB_USER,
            password=config.DB_PASSWORD,
            database=config.MOVES_OUTPUT_DB
        )

    def set_age_distribution_data(
        self, data: Union[Dict, pd.DataFrame]
    ) -> Dict[str, Any]:
        """Upload vehicle age distribution data to factor database.

        Args:
            data: Age distribution data to upload
        Returns:
            Dict[str, Any]: API response
        """
        try:
            # Convert DataFrame to dictionary if needed
            if isinstance(data, pd.DataFrame):
                records = data.to_dict('records')
            else:
                records = data if isinstance(data, list) else [data]
                
            # Prepare data for insertion
            data_tuples = []
            for record in records:
                data_tuples.append((
                    record.get('sourceTypeID') or record.get('source_type_id'),
                    record.get('ageID') or record.get('age_id'),
                    record.get('hourDayID') or record.get('hour_day_id'),
                    record.get('monthID') or record.get('month_id'),
                    record.get('yearID') or record.get('year_id'),
                    record.get('ageFraction') or record.get('age_fraction')
                ))
            
            # Insert or update age distribution data
            insert_query = """
                INSERT INTO ageDistribution 
                (sourceTypeID, ageID, hourDayID, monthID, yearID, ageFraction) 
                VALUES (%s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE ageFraction = VALUES(ageFraction)
            """
            
            affected_rows = self.factor_db_util.execute_many(insert_query, data_tuples)
            
            return {
                "status": "success",
                "message": f"Successfully inserted/updated {affected_rows} records",
                "records_processed": len(records)
            }
            
        except Exception as e:
            raise RuntimeError(f"Failed to upload age distribution data: {str(e)}")

    def set_road_vmt_data(self, data: Union[Dict, pd.DataFrame]):
        """Upload road VMT data to factor database.

        Args:
            data: Road VMT data to upload
        Returns:
            Dict[str, Any]: API response
        """
        try:
            # Convert DataFrame to dictionary if needed
            if isinstance(data, pd.DataFrame):
                records = data.to_dict('records')
            else:
                records = data if isinstance(data, list) else [data]
                
            # Prepare data for insertion
            data_tuples = []
            for record in records:
                data_tuples.append((
                    record.get('roadTypeID') or record.get('road_type_id'),
                    record.get('sourceTypeID') or record.get('source_type_id'),
                    record.get('VMT') or record.get('vmt'),
                    record.get('yearID') or record.get('year_id'),
                    record.get('monthID') or record.get('month_id'),
                    record.get('dayID') or record.get('day_id'),
                    record.get('hourID') or record.get('hour_id')
                ))
            
            # Insert or update road VMT data
            insert_query = """
                INSERT INTO roadVMT 
                (roadTypeID, sourceTypeID, VMT, yearID, monthID, dayID, hourID) 
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE VMT = VALUES(VMT)
            """
            
            affected_rows = self.factor_db_util.execute_many(insert_query, data_tuples)
            
            return {
                "status": "success",
                "message": f"Successfully inserted/updated {affected_rows} records",
                "records_processed": len(records)
            }
            
        except Exception as e:
            raise RuntimeError(f"Failed to upload road VMT data: {str(e)}")

    def _run_moves(self, scenario_id: str = "default_scenario", 
                   parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run MOVES model for a specific scenario using command-line interface.

        Based on EPA MOVES documentation, this method constructs and executes
        the command-line call to run MOVES with specified parameters.

        Args:
            scenario_id (str): Identifier for the scenario to run
            parameters (Dict[str, Any], optional): Additional parameters for the run

        Returns:
            Dict[str, Any]: Execution result with status and any output messages
        """
        try:
            # Set default MOVES installation path - in a real implementation,
            # this would likely come from a configuration file or environment variable
            moves_home = os.environ.get("MOVES_HOME", "/opt/moves")
            
            # Construct the MOVES command
            # Based on EPA documentation, MOVES can be run with:
            # java -cp "[CLASSPATH]" gov.epa.otaq.moves.master.commandLine.MOVESCommandLineRunner [options]
            
            # Basic command structure
            command_parts = [
                "java",
                "-cp",
                f'"{moves_home}/build/MOVES.jar:{moves_home}/lib/*"',  # Classpath
                "gov.epa.otaq.moves.master.commandLine.MOVESCommandLineRunner"
            ]
            
            # Add basic options
            command_parts.extend([
                f'-d "{moves_home}/database/MOVESConfiguration.mdf"',  # Database configuration
                f'-r "{scenario_id}"',  # Run name/scenario ID
                "-f CSV"  # Output format
            ])
            
            # Add additional parameters if provided
            if parameters:
                # Example parameters that could be passed:
                # -y 2020 (year)
                # -c "county" 
                # -s "state"
                # etc.
                for key, value in parameters.items():
                    if key == "year":
                        command_parts.append(f"-y {value}")
                    elif key == "county":
                        command_parts.append(f"-c {value}")
                    elif key == "state":
                        command_parts.append(f"-s {value}")
                    # Add more parameter mappings as needed
            
            # Combine all parts into final command
            command = " ".join(command_parts)
            
            # For safety in this demonstration, we'll print the command instead of executing it
            # In a real implementation, you would use:
            # result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=3600)
            
            print(f"Would execute MOVES command: {command}")
            
            # Check if MOVES is actually installed
            moves_installed = os.path.exists(moves_home)
            
            return {
                'success': True,
                'message': f"MOVES run prepared for scenario '{scenario_id}'",
                'command': command,
                'simulated_execution': True,  # Flag indicating this is a simulation
                'moves_installed': moves_installed,
                'installation_path_checked': moves_home
            }
            
        except Exception as e:
            return {
                'success': False,
                'return_code': -1,
                'stdout': '',
                'stderr': '',
                'error': f'Error preparing MOVES execution: {str(e)}'
            }

    def run_moves(self, scenario_id: str = "default_scenario",
                  parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Public interface to run MOVES model for a specific scenario.

        Args:
            scenario_id (str): Identifier for the scenario to run
            parameters (Dict[str, Any], optional): Additional parameters for the run

        Returns:
            Dict[str, Any]: Execution result with status and any output messages
        """
        return self._run_moves(scenario_id, parameters)

    def get_emission_factors(self):
        """Get emission factors from output database.

        Returns:
            Dict[str, Any]: Emission factors data
        """
        try:
            # Query emission rates from the rateperdistance table, which contains the key emission factors
            # Simplified query based on actual database structure
            query = """
                SELECT 
                    sourceTypeID,
                    roadTypeID,
                    fuelTypeID,
                    pollutantID,
                    ratePerDistance
                FROM rateperdistance
                ORDER BY sourceTypeID, roadTypeID, fuelTypeID, pollutantID
                LIMIT 1000
            """
            
            df = self.output_db_util.query_to_dataframe(query)
            results = df.to_dict('records')
            
            return {
                "status": "success",
                "data": results,
                "dataframe": df,
                "count": len(results)
            }
            
        except Exception as e:
            raise RuntimeError(f"Failed to retrieve emission factors: {str(e)}")

    def get_detailed_emission_data(self):
        """Get detailed emission data from the main movesoutput table.

        Returns:
            Dict[str, Any]: Detailed emission data
        """
        try:
            # Query detailed emission data from the main movesoutput table
            # Simplified query based on actual database structure
            query = """
                SELECT 
                    sourceTypeID,
                    roadTypeID,
                    fuelTypeID,
                    pollutantID,
                    processID,
                    emissionQuant,
                    yearID,
                    monthID,
                    dayID,
                    hourID
                FROM movesoutput
                ORDER BY sourceTypeID, roadTypeID, fuelTypeID, pollutantID
                LIMIT 1000
            """
            
            df = self.output_db_util.query_to_dataframe(query)
            results = df.to_dict('records')
            
            return {
                "status": "success",
                "data": results,
                "dataframe": df,
                "count": len(results)
            }
            
        except Exception as e:
            raise RuntimeError(f"Failed to retrieve detailed emission data: {str(e)}")