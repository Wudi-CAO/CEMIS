#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import csv
from datetime import datetime
import numpy as np
import pandas as pd
import os

import sys
import os

if __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",  "..", "src"))

import config

# Initialize statistics data structure
workday_stats = {}    # {road_id: {hour: {'total': sum, 'count': count}}}
non_workday_stats = {}
max_road_id = -1      # Record the maximum road_id across all files

# Generate time axis (0-23 hours)
t_values = np.arange(24)

# Data file root directory
base_dir = os.path.join(config.DATA_STORE_ROOT_DIR, "ROEdata", "speeddata", "202008-202108speed")

def create_avg_df(stats, max_road_id):
    global base_dir, workday_stats, non_workday_stats, t_values

    """Generate average speed table containing all roads (even if all are nan, keep the row)"""
    roads = list(range(max_road_id + 1))  # Full range of roads from 0 to max_road_id
    hours = list(range(24))
    df = pd.DataFrame(index=roads, columns=hours, dtype=float)
    # Fill data
    for road in roads:
        for hour in hours:
            hour_data = stats.get(road, {}).get(hour, None)
            if hour_data and hour_data['count'] > 0:
                df.at[road, hour] = round(hour_data['total'] / hour_data['count'])
            else:
                df.at[road, hour] = np.nan
    df.index = df.index + 1
    df.index.name = 'fid' # Road ID
    return df

def generate_speed_templates(params):
    global base_dir, workday_stats, non_workday_stats, max_road_id, t_values

    """Factory function to generate speed templates"""
    templates = {}
    for fclass, cfg in params.items():
        beta0 = cfg['beta0']
        betas = cfg['betas']
        mus = cfg['mus']
        sigmas = cfg['sigmas']
        
        # Vectorized speed curve calculation
        speed = beta0 * np.ones_like(t_values, dtype=np.float32)
        for beta, mu, sigma in zip(betas, mus, sigmas):
            exponent = -((t_values - mu) ** 2) / (2 * sigma ** 2)
            speed -= beta * np.exp(exponent)
        
        templates[fclass] = np.round(speed).astype(int)
    return templates

# Optimized vectorized fill function
def vectorized_fillna(df, templates):
    global base_dir, workday_stats, non_workday_stats, max_road_id, t_values

    """Vectorized filling with multiple templates support"""
    df = df.copy()
    hour_cols = list(range(24))
    
    # Process by road type in parallel
    for fclass, template in templates.items():
        mask = df['fclass'] == fclass
        df.loc[mask, hour_cols] = df.loc[mask, hour_cols].fillna(
            pd.Series(template, index=hour_cols)
        )
    return df

def run_calculate_road_avg_speed():
    global base_dir, workday_stats, non_workday_stats, max_road_id, t_values

    for day in range(1, 32):
        date_str = f'2021-08-{day:02d}'
        filename = rf"{config.DATA_STORE_ROOT_DIR}/ROEdata/speeddata/202008-202108speed/{date_str}_hour_speed.txt"
        print(filename)
        
        # Determine if it's a workday
        try:
            date_obj = datetime.strptime(date_str, '%Y-%m-%d')
        except ValueError:
            print(f"Date {date_str} is invalid, skipping")
            continue
        is_workday = date_obj.weekday() < 5  # 0-4 for Monday to Friday

        # Read file
        try:
            with open(filename, 'r') as f:
                reader = csv.reader(f)
                next(reader)  # Skip header row
                for road_id, row in enumerate(reader):
                    # Update maximum road_id
                    if road_id > max_road_id:
                        max_road_id = road_id
                    # Process speed for each hour
                    for hour, speed_str in enumerate(row):
                        speed_str = speed_str.strip().lower()
                        if speed_str == 'nan':
                            continue
                        try:
                            speed = float(speed_str)
                        except ValueError:
                            continue  # Invalid data, skip
                        # Update statistics
                        stats = workday_stats if is_workday else non_workday_stats
                        if road_id not in stats:
                            stats[road_id] = {}
                        if hour not in stats[road_id]:
                            stats[road_id][hour] = {'total': 0.0, 'count': 0}
                        stats[road_id][hour]['total'] += speed
                        stats[road_id][hour]['count'] += 1
        except FileNotFoundError:
            print(f"File {filename} not found, skipping")
            continue

    # Generate results (ensure all roads are included)
    workday_avg = create_avg_df(workday_stats, max_road_id)
    non_workday_avg = create_avg_df(non_workday_stats, max_road_id)
    # Convert index to column (keep fid)
    workday_avg = workday_avg.reset_index()
    non_workday_avg = non_workday_avg.reset_index()

    # Read road information table (assuming file path is road_info.csv)
    road_info_path = f"{base_dir}/ROEdata/post_map.csv"
    road_info = pd.read_csv(road_info_path, usecols=['fid', 'fclass'])  # Read only needed columns
    road_info = road_info.drop_duplicates(subset='fid')  # Ensure fid is unique

    # Merge fclass column (based on fid column)
    workday_avg = workday_avg.merge(road_info[['fid', 'fclass']], on='fid', how='left')
    non_workday_avg = non_workday_avg.merge(road_info[['fid', 'fclass']], on='fid', how='left')

    # Reorder columns (put fclass after fid)
    cols = ['fid', 'fclass'] + list(range(24))
    workday_avg = workday_avg[cols]
    non_workday_avg = non_workday_avg[cols]

    # Check nan speed values, fit with formula
    """
    v(t)=β0 - β1*ℯ^(-(((t-μ1)^(2))/(2*σ1^(2))))
            - β2*ℯ^(-(((t-μ2)^(2))/(2*σ2^(2))))
            - β3*ℯ^(-(((t-μ3)^(2))/(2*σ3^(2))))
    β0	Base speed during non-peak hours	 50 km/h	
    β1, β2, β3	Speed drop amplitude	15 km/h	
    μ1, μ2, μ3	Peak center time	8 AM
    σ1, σ2, σ3	Peak duration width (hours)
    workday:
    'motorway': {'beta0': 88,
            'betas': [15, 15, 15],
            'mus': [8, 18, 13],
            'sigmas': [1, 1, 4]
            }
    'trunk': {'beta0': 74,
            'betas': [23, 23, 5],
            'mus': [8.5, 18.5, 12.5],
            'sigmas': [1, 1, 4]
            }
    'primary': {'beta0': 48,
            'betas': [7, 7, 3],
            'mus': [8, 18, 12],
            'sigmas': [1, 1, 4]
            }
    'secondary': {'beta0': 48,
            'betas': [7, 7, 3],
            'mus': [8.5, 17.5, 12],
            'sigmas': [1, 1, 4]
            }
    'tertiary': {'beta0': 39,
            'betas': [4, 4, 3],
            'mus': [8.5, 17.5, 12],
            'sigmas': [1, 1, 4]
            }

    non_workday:
    'motorway': {'beta0': 89,
            'betas': [15, 15, 15],
            'mus': [9, 19, 13],
            'sigmas': [1, 1, 4]
            }
    'trunk': {'beta0': 75,
            'betas': [16, 16.8, 10],
            'mus': [8.5, 18.5, 13],
            'sigmas': [1, 1, 4]
            }
    'primary': {'beta0': 49,
            'betas': [5, 5, 3],
            'mus': [9, 18.5, 13],
            'sigmas': [1, 1, 4]
            }
    'secondary': {'beta0': 49,
            'betas': [5, 5, 3],
            'mus': [8.5, 18.5, 13],
            'sigmas': [1, 1, 4]
            }
    'tertiary': {'beta0': 40,
            'betas': [3, 3, 3],
            'mus': [8.5, 18, 12],
            'sigmas': [1, 1, 4]
            }

    """

    # Define parameter configurations for workdays and non-workdays
    workday_params = {
        'motorway': {'beta0': 88, 'betas': [15, 15, 15], 'mus': [8, 18, 13], 'sigmas': [1, 1, 4]},
        'trunk': {'beta0': 74, 'betas': [23, 23, 5], 'mus': [8.5, 18.5, 12.5], 'sigmas': [1, 1, 4]},
        'primary': {'beta0': 48, 'betas': [7, 7, 3], 'mus': [8, 18, 12], 'sigmas': [1, 1, 4]},
        'secondary': {'beta0': 48, 'betas': [7, 7, 3], 'mus': [8.5, 17.5, 12], 'sigmas': [1, 1, 4]},
        'tertiary': {'beta0': 39, 'betas': [4, 4, 3], 'mus': [8.5, 17.5, 12], 'sigmas': [1, 1, 4]}
    }

    non_workday_params = {
        'motorway': {'beta0': 89, 'betas': [15, 15, 15], 'mus': [9, 19, 13], 'sigmas': [1, 1, 4]},
        'trunk': {'beta0': 75, 'betas': [16, 16.8, 10], 'mus': [8.5, 18.5, 13], 'sigmas': [1, 1, 4]},
        'primary': {'beta0': 49, 'betas': [5, 5, 3], 'mus': [9, 18.5, 13], 'sigmas': [1, 1, 4]},
        'secondary': {'beta0': 49, 'betas': [5, 5, 3], 'mus': [8.5, 18.5, 13], 'sigmas': [1, 1, 4]},
        'tertiary': {'beta0': 40, 'betas': [3, 3, 3], 'mus': [8.5, 18, 12], 'sigmas': [1, 1, 4]}
    }

    # Generate templates for both date types
    workday_templates = generate_speed_templates(workday_params)
    non_workday_templates = generate_speed_templates(non_workday_params)

    # Apply different templates to fill data
    workday_avg = vectorized_fillna(workday_avg, workday_templates)
    non_workday_avg = vectorized_fillna(non_workday_avg, non_workday_templates)
    # Save results
    workday_avg.to_csv(f'{config.DATA_STORE_ROOT_DIR}/results/weekday_avgSpeed.csv', 
                    index=False, float_format='%.0f')
    non_workday_avg.to_csv(f'{config.DATA_STORE_ROOT_DIR}/results/weekend_avgSpeed.csv', 
                        index=False, float_format='%.0f')

if __name__ == "__main__":
    run_calculate_road_avg_speed()