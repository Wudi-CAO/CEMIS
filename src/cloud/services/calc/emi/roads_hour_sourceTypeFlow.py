#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import os
import sys

# Add project path to system path
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
import config

def run_generate_type_flow(input_dir, output_dir):
    """
    Generate flow data by source type
    
    Parameters:
    input_dir: Input directory containing flow data files for various vehicle types
    output_dir: Output directory to generate flow data classified by source type
    """
    # Configuration parameters
    date_types = ['weekday', 'weekend']
    vehicle_types = ['11MC', '21LB', '32LT', '41MB', '42HB', '52MT', '62HT']
    hour_cols = [str(h) for h in range(24)]  # Uniform column names as strings
    flow_cols = hour_cols + ['avg']
    
    # Create output directory
    os.makedirs(output_dir, exist_ok=True)
    
    for date_type in date_types:
        # Storage for total flow of each source type
        type_flows = {}
        
        for vt in vehicle_types:
            # Construct file path
            flow_path = os.path.join(input_dir, f"{date_type}_{vt}_Flow.csv")
            
            # Check if file exists
            if os.path.exists(flow_path):
                # Read flow data
                flow_df = pd.read_csv(flow_path)
                
                # Ensure required columns exist
                required_cols = ['fid', 'fclass'] + flow_cols
                if all(col in flow_df.columns for col in required_cols):
                    # Group by fclass (source type) and sum flows
                    grouped = flow_df.groupby('fclass')[flow_cols].sum().reset_index()
                    
                    # Accumulate to total flow of corresponding source type
                    for _, row in grouped.iterrows():
                        fclass = row['fclass']
                        if fclass not in type_flows:
                            # Initialize a new DataFrame
                            type_flows[fclass] = pd.DataFrame(columns=['fclass'] + flow_cols)
                        
                        # Add current row data
                        new_row = row.to_dict()
                        new_row['fclass'] = fclass
                        type_flows[fclass] = pd.concat([
                            type_flows[fclass], 
                            pd.DataFrame([new_row])
                        ], ignore_index=True)
            
        # Save total flow data for each source type
        for fclass, flow_data in type_flows.items():
            # Sum flows for the same fid
            if 'fid' in flow_data.columns:
                aggregated = flow_data.groupby('fid')[flow_cols].sum().reset_index()
                aggregated['fclass'] = fclass
                
                # Save results
                output_path = os.path.join(output_dir, f"{date_type}_type{fclass}_Flow.csv")
                aggregated.to_csv(output_path, index=False)
                
    print(f"Source type flow data has been generated and saved to: {output_dir}")

# Can be run directly as a script if needed
if __name__ == "__main__":
    # Example usage
    input_dir = os.path.join(config.DATA_STORE_ROOT_DIR, "MOVES", "input_flow")
    output_dir = os.path.join(config.DATA_STORE_ROOT_DIR, "MOVES", "output_type_flow")
    
    # Create example directories
    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)
    
    # Run function
    run_generate_type_flow(input_dir, output_dir)