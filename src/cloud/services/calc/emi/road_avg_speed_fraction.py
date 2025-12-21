#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import numpy as np
from scipy.stats import norm, truncnorm
from scipy.optimize import root_scalar
import pandas as pd

import sys
import os

if __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",  "..", "src"))

import config
from services.calc.patches.transformer import restore_all_numeric_keys
from utils.logger import LoggerLevel, RemoteLogger

rlog = RemoteLogger()

# Different vehicle types sourceTyeID
vehicle_type_map = {
    11: "motorcycle",
    21: "passenger_car_small",
    32: "light_duty_truck",
    41: "medium_passenger_vehicle",
    42: "heavy_passenger_vehicle",
    52: "medium_truck",
    62: "heavy_truck",
}
# Different road types roadTypeID
road_type_map = {
    2: "Rural_Restricted_2",
    3: "Rural_Unrestricted_3",
    4: "Urban_Restricted_4",
    5: "Urban_Unrestricted_5",
}
# Using hourly average speeds, fit vehicle speeds using truncated normal distribution
avg_speeds = [  # [roadTypeID,hourDayID,avgspeed]
    # ================== roadTypeID=2 ==================
    # Weekend (hourDayID=hour*10+2)
    [2, 12, 75],
    [2, 22, 75],
    [2, 32, 70],
    [2, 42, 70],
    [2, 52, 80],
    [2, 62, 80],
    [2, 72, 80],
    [2, 82, 80],
    [2, 92, 75],
    [2, 102, 75],
    [2, 112, 75],
    [2, 122, 75],
    [2, 132, 75],
    [2, 142, 75],
    [2, 152, 75],
    [2, 162, 75],
    [2, 172, 75],
    [2, 182, 75],
    [2, 192, 75],
    [2, 202, 75],
    [2, 212, 75],
    [2, 222, 75],
    [2, 232, 75],
    [2, 242, 75],
    # Weekday (hourDayID=hour*10+1)
    [2, 11, 65],
    [2, 21, 65],
    [2, 31, 60],
    [2, 41, 55],
    [2, 51, 50],
    [2, 61, 45],
    [2, 71, 40],
    [2, 81, 40],
    [2, 91, 40],
    [2, 101, 45],
    [2, 111, 50],
    [2, 121, 55],
    [2, 131, 60],
    [2, 141, 65],
    [2, 151, 70],
    [2, 161, 75],
    [2, 171, 75],
    [2, 181, 75],
    [2, 191, 75],
    [2, 201, 75],
    [2, 211, 70],
    [2, 221, 70],
    [2, 231, 70],
    [2, 241, 70],
    # ================== roadTypeID=3 ==================
    # Weekend (hourDayID=hour*10+2)
    [3, 12, 90],
    [3, 22, 90],
    [3, 32, 85],
    [3, 42, 85],
    [3, 52, 90],
    [3, 62, 90],
    [3, 72, 90],
    [3, 82, 90],
    [3, 92, 90],
    [3, 102, 90],
    [3, 112, 90],
    [3, 122, 90],
    [3, 132, 90],
    [3, 142, 90],
    [3, 152, 90],
    [3, 162, 90],
    [3, 172, 90],
    [3, 182, 90],
    [3, 192, 90],
    [3, 202, 90],
    [3, 212, 90],
    [3, 222, 90],
    [3, 232, 90],
    [3, 242, 90],
    # Weekday (hourDayID=hour*10+1)
    [3, 11, 80],
    [3, 21, 80],
    [3, 31, 75],
    [3, 41, 70],
    [3, 51, 65],
    [3, 61, 60],
    [3, 71, 55],
    [3, 81, 55],
    [3, 91, 55],
    [3, 101, 60],
    [3, 111, 65],
    [3, 121, 70],
    [3, 131, 75],
    [3, 141, 80],
    [3, 151, 85],
    [3, 161, 90],
    [3, 171, 90],
    [3, 181, 90],
    [3, 191, 90],
    [3, 201, 90],
    [3, 211, 90],
    [3, 221, 90],
    [3, 231, 90],
    [3, 241, 90],
    # ================== roadTypeID=4 ==================
    # Weekend (hourDayID=hour*10+2)
    [4, 12, 50],
    [4, 22, 50],
    [4, 32, 45],
    [4, 42, 45],
    [4, 52, 50],
    [4, 62, 50],
    [4, 72, 50],
    [4, 82, 50],
    [4, 92, 50],
    [4, 102, 50],
    [4, 112, 50],
    [4, 122, 50],
    [4, 132, 50],
    [4, 142, 50],
    [4, 152, 50],
    [4, 162, 50],
    [4, 172, 50],
    [4, 182, 50],
    [4, 192, 50],
    [4, 202, 50],
    [4, 212, 50],
    [4, 222, 50],
    [4, 232, 50],
    [4, 242, 50],
    # Weekday (hourDayID=hour*10+1)
    [4, 11, 40],
    [4, 21, 40],
    [4, 31, 35],
    [4, 41, 30],
    [4, 51, 25],
    [4, 61, 20],
    [4, 71, 15],
    [4, 81, 15],
    [4, 91, 15],
    [4, 101, 20],
    [4, 111, 25],
    [4, 121, 30],
    [4, 131, 35],
    [4, 141, 40],
    [4, 151, 45],
    [4, 161, 50],
    [4, 171, 50],
    [4, 181, 50],
    [4, 191, 50],
    [4, 201, 50],
    [4, 211, 45],
    [4, 221, 45],
    [4, 231, 45],
    [4, 241, 45],
    # ================== roadTypeID=5 ==================
    # Weekend (hourDayID=hour*10+2)
    [5, 12, 60],
    [5, 22, 60],
    [5, 32, 55],
    [5, 42, 55],
    [5, 52, 60],
    [5, 62, 60],
    [5, 72, 60],
    [5, 82, 60],
    [5, 92, 60],
    [5, 102, 60],
    [5, 112, 60],
    [5, 122, 60],
    [5, 132, 60],
    [5, 142, 60],
    [5, 152, 60],
    [5, 162, 60],
    [5, 172, 60],
    [5, 182, 60],
    [5, 192, 60],
    [5, 202, 60],
    [5, 212, 60],
    [5, 222, 60],
    [5, 232, 60],
    [5, 242, 60],
    # Weekday (hourDayID=hour*10+1)
    [5, 11, 50],
    [5, 21, 50],
    [5, 31, 45],
    [5, 41, 40],
    [5, 51, 35],
    [5, 61, 30],
    [5, 71, 25],
    [5, 81, 25],
    [5, 91, 25],
    [5, 101, 30],
    [5, 111, 35],
    [5, 121, 40],
    [5, 131, 45],
    [5, 141, 50],
    [5, 151, 55],
    [5, 161, 60],
    [5, 171, 60],
    [5, 181, 60],
    [5, 191, 60],
    [5, 201, 60],
    [5, 211, 60],
    [5, 221, 60],
    [5, 231, 60],
    [5, 241, 60],
]

# Standard deviation coefficient
coeff_var = 0.36

# Speed bin size
speed_bin_size = 5

# Speed range
min_speed = 0.5
max_speed = 100.5

# Number of speed bins
num_bins = int((max_speed - min_speed) / speed_bin_size)

# Create speed bins
speed_bins = np.arange(min_speed, max_speed + speed_bin_size, speed_bin_size)

# Create bin centers
bin_centers = speed_bins[:-1] + speed_bin_size / 2

def get_truncated_normal(mean=0, sd=1, low=0, upp=10):
    """Generate truncated normal distribution."""
    return truncnorm(
        (low - mean) / sd, (upp - mean) / sd, loc=mean, scale=sd)

def calculate_speed_distribution(avg_speed, std_dev):
    """Calculate speed distribution based on average speed and standard deviation."""
    # Generate truncated normal distribution
    dist = get_truncated_normal(mean=avg_speed, sd=std_dev, low=min_speed, upp=max_speed - 0.1)
    
    # Calculate probability density for each bin
    pdf_values = dist.pdf(bin_centers)
    
    # Normalize to get probabilities
    probabilities = pdf_values / np.sum(pdf_values)
    
    return probabilities

def calculate_speed_dist_df(speed_adjustment=1.0, road_config=None):
    """Calculate speed distribution dataframe.
    
    Args:
        speed_adjustment (float): Speed adjustment factor
        road_config (dict): Custom road configuration
        
    Returns:
        pd.DataFrame: Speed distribution dataframe
    """
    # Adjust average speeds
    adjusted_speeds = []
    for item in avg_speeds:
        road_type_id, hour_day_id, avg_speed = item
        adjusted_speed = avg_speed * speed_adjustment
        adjusted_speeds.append([road_type_id, hour_day_id, adjusted_speed])
    
    # Override with custom road configuration if provided
    if road_config:
        for i, item in enumerate(adjusted_speeds):
            road_type_id, hour_day_id, avg_speed = item
            key = f"{road_type_id}_{hour_day_id}"
            if key in road_config:
                adjusted_speeds[i][2] = road_config[key] * speed_adjustment
    
    # Calculate distributions
    results = []
    for road_type_id, hour_day_id, avg_speed in adjusted_speeds:
        std_dev = avg_speed * coeff_var
        probabilities = calculate_speed_distribution(avg_speed, std_dev)
        
        for i, prob in enumerate(probabilities):
            if prob > 1e-6:  # Only include non-zero probabilities
                results.append({
                    'roadTypeID': road_type_id,
                    'hourDayID': hour_day_id,
                    'avgSpeed': avg_speed,
                    'speedBinID': i + 1,
                    'speedBinLower': speed_bins[i],
                    'speedBinUpper': speed_bins[i + 1],
                    'probability': prob
                })
    
    # Create dataframe
    df = pd.DataFrame(results)
    
    # Sort by roadTypeID, hourDayID, speedBinID
    df = df.sort_values(['roadTypeID', 'hourDayID', 'speedBinID']).reset_index(drop=True)
    
    return df

def run_calculate_dist(speed_adjustment=1.0, road_config=None):
    """Run speed distribution calculation and save to file.
    
    Args:
        speed_adjustment (float): Speed adjustment factor
        road_config (dict): Custom road configuration
        
    Returns:
        str: Path to the output file
    """
    # Calculate speed distribution
    df = calculate_speed_dist_df(speed_adjustment, road_config)
    
    # Save to file
    output_dir = os.path.join(config.DATA_STORE_ROOT_DIR, "temp")
    os.makedirs(output_dir, exist_ok=True)
    output_file = os.path.join(output_dir, "speed_distribution.csv")
    df.to_csv(output_file, index=False)
    
    return output_file

# For direct execution
if __name__ == "__main__":
    # Example usage
    print("Calculating speed distribution...")
    output_file = run_calculate_dist()
    print(f"Speed distribution saved to: {output_file}")