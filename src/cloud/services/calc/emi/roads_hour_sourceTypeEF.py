#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import numpy as np

import sys
import os

if __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",  "..", "src"))


# ================= Part 1: Preprocess emission factor table =================
# Define standardized speed interval classifications
speed_bins = [
    (0, 0),         # Level 0
    (0, 4),         # Level 1
    (4, 12),        # Level 2
    (12, 20),       # Level 3
    (20, 28),       # Level 4
    (28, 36),       # Level 5
    (36, 44),       # Level 6
    (44, 52),       # Level 7
    (52, 60),       # Level 8
    (60, 68),       # Level 9
    (68, 76),       # Level 10
    (76, 84),       # Level 11
    (84, 92),       # Level 12
    (92, 100),      # Level 13
    (100, 108),     # Level 14
    (108, 116),     # Level 15
    (116, float('inf')) # Level 16
]

# Read CO2 emission factor table
co2_data = {
    'avgSpeedBinID': [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16],
    '11MC': [
        0.00000, 0.64559, 0.37882, 0.24769, 0.20833, 0.18565, 0.17372, 0.16565, 0.17088, 0.17661, 
        0.18123, 0.18754, 0.18754, 0.18754, 0.18754, 0.18754, 0.18754
    ],
    '21LB': [
        1.45957, 0.84809, 0.47110, 0.28307, 0.22219, 0.18778, 0.16674, 0.15097, 0.14360, 0.13876, 
        0.13506, 0.13169, 0.12814, 0.12615, 0.12804, 0.13303, 0.14054
    ],
    '32LT': [
        2.09501, 1.20021, 0.67470, 0.41286, 0.32859, 0.27566, 0.24687, 0.22475, 0.21612, 0.21097, 
        0.20685, 0.20199, 0.19663, 0.19381, 0.19381, 0.19381, 0.19381
    ],
    '41MB': [
        2.74830, 2.13718, 1.28356, 0.83836, 0.71340, 0.64242, 0.58076, 0.57472, 0.52050, 0.51312, 
        0.50819, 0.51084, 0.51302, 0.51302, 0.51302, 0.51302, 0.51302
    ],
    '42HB': [
        3.90526, 2.81751, 1.61772, 1.09618, 0.93525, 0.82581, 0.74450, 0.70782, 0.64824, 0.62440, 
        0.60612, 0.58810, 0.58421, 0.58421, 0.58421, 0.58421, 0.58421
    ],
    '52MT': [
        2.70271, 1.97090, 1.15245, 0.76466, 0.64870, 0.57721, 0.52053, 0.51003, 0.44559, 0.43439, 
        0.42610, 0.42290, 0.42028, 0.42028, 0.42028, 0.42028, 0.42028
    ],
    '62HT': [
        3.91721, 3.34734, 1.99581, 1.33540, 1.20080, 1.09541, 1.01037, 0.98606, 0.86530, 0.84918, 
        0.83664, 0.80205, 0.76503, 0.76503, 0.76503, 0.76503, 0.76503
    ]
}

co2_df = pd.DataFrame(co2_data).set_index('avgSpeedBinID')

# ================= Part 2: Speed matching function =================
def get_speed_level(speed):
    global speed_bins, co2_data, co2_df

    """Map actual speed to avgSpeedBinID"""
    if pd.isna(speed):
        return np.nan
    for level, (low, high) in enumerate(speed_bins):
        if low <= speed < high:
            return level
    return np.nan  # Out of defined range

# ================= Part 3: Process average speed file =================
def process_speed_file(input_file, output_prefix):
    global speed_bins, co2_data, co2_df

    """Process a single speed file"""
    import config
    # Define default speed mapping table for road types
    DEFAULT_SPEEDS = {
        "motorway": 80,
        "trunk": 60,
        "primary": 45,
        "secondary": 45,
        "tertiary": 30
    }
    
    # Read new format file (keep fid column)
    speed_df = pd.read_csv(input_file, dtype={'fid': int})
    
    # Create result DF for each vehicle type (keep fid and fclass)
    vehicle_types = co2_df.columns
    result_dfs = {
        vt: speed_df.set_index('fid')[['fclass']].copy() for vt in vehicle_types
    }
    
    # Iterate through 24-hour data for each road
    for _, row in speed_df.iterrows():
        fid = row['fid']
        fclass = row['fclass']
        hour_speeds = row[2:].values  # Skip first two columns (fid,fclass), take 24-hour data
        
        # Preprocess speed data
        processed_speeds = []
        for speed in hour_speeds:
            # Handle missing values
            if pd.isna(speed):
                # Get default speed for this road type
                speed = DEFAULT_SPEEDS.get(fclass, 40)  # 40 as fallback default value
            processed_speeds.append(speed)
        
        # Process hourly data (using preprocessed speeds)
        for hour_idx, speed in enumerate(processed_speeds):
            level = get_speed_level(speed)
            
            # Update all vehicle type results
            for vt in vehicle_types:
                result_dfs[vt].at[fid, str(hour_idx)] = co2_df.loc[level, vt]
    
    # Save results (maintain original column order)
    for vt in vehicle_types:
        # vt = vehicle_types[1]
        # Maintain fid, fclass + 24-hour column order
        result_df = result_dfs[vt].reset_index()
        cols = ['fid', 'fclass'] + [str(i) for i in range(24)]
        result_df = result_df[cols]
        # Add average column (key code)
        result_df['avg'] = result_df[[str(i) for i in range(24)]].mean(axis=1).round(5)
        result_df.to_csv(
            rf"{config.DATA_STORE_ROOT_DIR}\results\{output_prefix}_{vt}_EF_CO2.csv",
            index=False)

# ================= External interface =================
def run_generate_type_ef():
    import config

    # Process weekday data
    process_speed_file(f'{config.DATA_STORE_ROOT_DIR}/results/weekday_avgSpeed.csv', "weekday")
    
    # Process non-workday data
    process_speed_file(f'{config.DATA_STORE_ROOT_DIR}/results/weekend_avgSpeed.csv', "weekend")

# ================= Execute processing =================
if __name__ == "__main__":
    run_generate_type_ef()