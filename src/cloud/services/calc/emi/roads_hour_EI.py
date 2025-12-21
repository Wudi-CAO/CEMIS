# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Created on Tue Apr 22 19:39:12 2025

@author: wdcao
"""

import pandas as pd
import os
import sys

# Add project path to system path
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
import config

def run_calculate_ei(EF_dir, Flow_dir, output_dir, road_info_path=None):
    """Calculate and save emission intensity data"""
    # Configuration parameters
    date_types = ['weekday', 'weekend']
    vehicle_types = ['11MC', '21LB', '32LT', '41MB', '42HB', '52MT', '62HT']
    hour_cols = [str(h) for h in range(24)] # Uniform column names as strings
    emission_cols = hour_cols + ['avg']
    
    # Read road information table
    if road_info_path is None:
        road_info_path = os.path.join(config.DATA_STORE_ROOT_DIR, "ROEdata", "post_map.csv")
    
    road_info = pd.read_csv(
        road_info_path, 
        usecols=['fid','x_s','y_s','x_e','y_e','road_len']   # Read only needed columns
        ).drop_duplicates(subset='fid')  # Ensure fid is unique
    
    for date_type in date_types:
        total_ei = pd.DataFrame()
        
        for vt in vehicle_types:
            # date_type = date_types[0]
            # vt = vehicle_types[1]
            # Construct file paths
            EF_path = os.path.join(EF_dir, f"{date_type}_{vt}_EF_CO2.csv")
            Flow_path = os.path.join(Flow_dir, f"{date_type}_{vt}_Flow.csv")
            ei_output_path = os.path.join(output_dir, f"{date_type}_{vt}_EI_CO2.csv")  # Emission intensity file
            e_output_path = os.path.join(output_dir, f"{date_type}_{vt}_E_CO2.csv")    # Total emission file

            # Read data
            if os.path.exists(EF_path) and os.path.exists(Flow_path):
                ef_df = pd.read_csv(EF_path)
                flow_df = pd.read_csv(Flow_path)
                
                # Align data
                merged = ef_df.merge(flow_df, 
                                   on=['fid', 'fclass'],
                                   suffixes=('_EF', '_Flow'),
                                   how='outer')
                
                # Calculate hourly emissions
                for h in hour_cols:
                    merged[h] = merged[f"{h}_EF"] * merged[f"{h}_Flow"]
                
                # Calculate average emissions
                merged['avg'] = merged['avg_EF'] * merged['avg_Flow']
                
                # Organize output format
                result = merged[['fid', 'fclass'] + emission_cols].copy()
                result[emission_cols] = result[emission_cols].round(3)
                
                # Accumulate to total
                current_ei = result.set_index(['fid', 'fclass'])
                if total_ei.empty:
                    total_ei = current_ei
                else:
                    total_ei = total_ei.add(current_ei, fill_value=0)
                
                # Merge road information columns (based on fid column)
                result = result.merge(road_info, on='fid', how='left')    
                
                # Save results
                result.to_csv(ei_output_path, index=False)
                
                # Calculate total emissions (kg) = emission intensity(kg/km) * road length(m) * 0.001
                e_df = result.copy()
                # Use mul method for vectorized computation
                e_df[emission_cols] = e_df[emission_cols].mul(e_df['road_len'], axis=0) * 0.001
                e_df[emission_cols] = e_df[emission_cols].round(3)
                
                # Save total emissions (kg)
                e_df.to_csv(e_output_path, index=False)
                
        total_ei = total_ei.reset_index().merge(road_info,on='fid', how='left') # Convert index to columns
        total_ei[emission_cols] = total_ei[emission_cols].round(3)
        total_ei = total_ei.sort_values('fid') 
        total_ei.to_csv(
            os.path.join(output_dir, f"{date_type}_total_EI_CO2.csv"),
            index=False
            )
        # Calculate total emissions
        total_e = total_ei.copy()
        # Use mul method for vectorized computation
        total_e[emission_cols] = total_e[emission_cols].mul(total_e['road_len'], axis=0) * 0.001
        total_e[emission_cols] = total_e[emission_cols].round(3)
        
        total_e.to_csv(
            os.path.join(output_dir, f"{date_type}_total_E_CO2.csv"),
            index=False
            )


def run_calculate_annual_emissions(output_dir):
    # Define day count constants
    WORKDAYS = 250
    WEEKEND_DAYS = 115
    
    # Read weekday and non-workday emission data
    df_weekday = pd.read_csv(os.path.join(output_dir,'weekday_total_E_CO2.csv'))
    df_weekend = pd.read_csv(os.path.join(output_dir,'weekend_total_E_CO2.csv'))
    
    # Calculate weekday annual emissions (tCO2)
    df_weekday['tCO2'] = df_weekday['avg'] * 24 * WORKDAYS * 0.001
    
    # Calculate non-workday annual emissions (tCO2)
    df_weekend['tCO2'] = df_weekend['avg'] * 24 * WEEKEND_DAYS * 0.001
    
    # Merge annual emissions
    df_total = pd.merge(
        df_weekday[['fid', 'tCO2']],
        df_weekend[['fid', 'tCO2']],
        on='fid',
        suffixes=('_weekday', '_weekend')
    )
    df_total['tCO2'] = df_total['tCO2_weekday'] + df_total['tCO2_weekend']
    
    # Add road information
    df_info = df_weekday[['fid', 'fclass', 'x_s', 'y_s', 'x_e', 'y_e']]
    df_result = pd.merge(df_info, df_total[['fid', 'tCO2']], on='fid')
    
    # Save results
    output_file = os.path.join(output_dir,'Transportation_GHG_scope1_2021.csv')
    df_result.to_csv(output_file, index=False)
    print(f"Results saved to {output_file}")