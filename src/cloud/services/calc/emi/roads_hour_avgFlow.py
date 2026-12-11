#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
motorway:
    q = v / (0.00706 + 0.43814 / (90 - v) + 0.000456 * v)
trunk:    
    q = v / (0.00804 + 0.26176 / (75 - v) + 0.000349 * v)
primary & secondary:
    q = -55.9 * v * ln(v / 50.1)
tertiary:
    q = -31.3 * v * ln(v / 43.6)

Vehicle flow here is per lane (veh/lane/h)
"""
import pandas as pd
import numpy as np
import math
import os
import sys

# Add project path to system path
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..', '..'))

def calculate_flow_by_road_type(speed, road_type):
    """
    Calculate flow based on road type and speed
    
    Parameters:
    speed: Speed (km/h)
    road_type: Road type ('motorway', 'trunk', 'primary', 'secondary', 'tertiary')
    
    Returns:
    flow: Flow (veh/lane/h)
    """
    # Ensure speed is within reasonable range
    if speed <= 0:
        return 0
        
    try:
        if road_type == 'motorway':
            # motorway: q = v / (0.00706 + 0.43814 / (90 - v) + 0.000456 * v)
            if speed >= 90:
                return 0  # Avoid division by zero
            flow = speed / (0.00706 + 0.43814 / (90 - speed) + 0.000456 * speed)
        elif road_type == 'trunk':
            # trunk: q = v / (0.00804 + 0.26176 / (75 - v) + 0.000349 * v)
            if speed >= 75:
                return 0  # Avoid division by zero
            flow = speed / (0.00804 + 0.26176 / (75 - speed) + 0.000349 * speed)
        elif road_type in ['primary', 'secondary']:
            # primary & secondary: q = -55.9 * v * ln(v / 50.1)
            if speed >= 50.1:
                return 0  # Avoid negative or zero logarithm
            flow = -55.9 * speed * math.log(speed / 50.1)
        elif road_type == 'tertiary':
            # tertiary: q = -31.3 * v * ln(v / 43.6)
            if speed >= 43.6:
                return 0  # Avoid negative or zero logarithm
            flow = -31.3 * speed * math.log(speed / 43.6)
        else:
            # Default case, return 0
            flow = 0
            
        return max(0, flow)  # Ensure flow is not negative
    except (ValueError, ZeroDivisionError, OverflowError):
        # Handle mathematical calculation errors
        return 0

LANE_CONFIG = {"motorway": 3, "trunk": 3, "primary": 3, "secondary": 2, "tertiary": 1.5}
DEFAULT_SPEEDS = {"motorway": 80, "trunk": 60, "primary": 45, "secondary": 45, "tertiary": 30}
FLOW_SPEED_LIMITS = {
    "motorway": (90, 88),
    "trunk": (75, 74),
    "primary": (50, 49),
    "secondary": (50, 49),
    "tertiary": (43.6, 40),
}


def calculate_hourly_road_flow(speeds, classes):
    """Convert typical-day speeds to veh/h using the archived Beijing model."""
    result = np.empty_like(speeds, dtype=float)
    for road_class, (threshold, replacement_speed) in FLOW_SPEED_LIMITS.items():
        rows = classes == road_class
        class_speeds = speeds[rows]
        effective_speeds = np.where(class_speeds >= threshold, replacement_speed, class_speeds)
        unique, indices = np.unique(effective_speeds, return_inverse=True)
        rates = [
            round(calculate_flow_by_road_type(speed, road_class) * LANE_CONFIG[road_class], 2)
            for speed in unique
        ]
        result[rows] = np.asarray(rates)[indices].reshape(class_speeds.shape)
    return result


def run_calculate_road_avg_flow(input_speed_file=None, output_flow_file=None):
    """
    Calculate road average flow
    
    Parameters:
    input_speed_file: Input average speed file path
    output_flow_file: Output average flow file path
    """
    if input_speed_file is None or output_flow_file is None:
        import config

    if input_speed_file is None:
        input_speed_file = os.path.join(config.DATA_STORE_ROOT_DIR, "MOVES", "avg_speed_results.csv")
    
    if output_flow_file is None:
        output_flow_file = os.path.join(config.DATA_STORE_ROOT_DIR, "MOVES", "avg_flow_results.csv")
    
    # Create output directory (if it doesn't exist)
    output_dir = os.path.dirname(output_flow_file)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    
    try:
        # Read average speed data
        if os.path.exists(input_speed_file):
            speed_data = pd.read_csv(input_speed_file)
        else:
            # If input file does not exist, create sample data
            print(f"Warning: Input file {input_speed_file} not found. Creating sample data.")
            speed_data = pd.DataFrame({
                'road_id': range(1, 11),
                'road_type': ['motorway', 'trunk', 'primary', 'secondary', 'tertiary'] * 2,
                'avg_speed': [80, 65, 45, 40, 35] * 2  # Sample speed data
            })
        
        # Calculate average flow for each road
        flow_results = []
        for _, row in speed_data.iterrows():
            road_id = row.get('road_id', row.get('fid', 0))  # Support different column names
            road_type = row.get('road_type', row.get('fclass', ''))  # Support different column names
            avg_speed = row.get('avg_speed', row.get('average_speed', 0))  # Support different column names
            
            avg_flow = calculate_flow_by_road_type(avg_speed, road_type)
            
            flow_results.append({
                'road_id': road_id,
                'road_type': road_type,
                'avg_speed': avg_speed,
                'avg_flow': round(avg_flow, 2)
            })
        
        # Convert to DataFrame and save
        flow_df = pd.DataFrame(flow_results)
        flow_df.to_csv(output_flow_file, index=False)
        
        print(f"Road average flow calculation completed. Results saved to: {output_flow_file}")
        return flow_df
        
    except Exception as e:
        print(f"Error calculating road average flow: {str(e)}")
        raise

# If this script is run directly
if __name__ == "__main__":
    # Example usage
    run_calculate_road_avg_flow()