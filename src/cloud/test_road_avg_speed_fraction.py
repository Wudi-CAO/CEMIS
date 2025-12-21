#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Test script for road_avg_speed_fraction module.
This script tests the functionality of the road_avg_speed_fraction module.
"""

import sys
import os

# Add the project root to the path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from services.calc.emi.road_avg_speed_fraction import run_calculate_dist, calculate_speed_dist_df


def test_road_avg_speed_fraction():
    """Test the road_avg_speed_fraction functionality."""
    print("Testing road_avg_speed_fraction module...")
    
    try:
        # Test run_calculate_dist function
        print("\nTesting run_calculate_dist...")
        try:
            result_filepath = run_calculate_dist()
            print(f"  run_calculate_dist succeeded.")
            print(f"  Result file: {result_filepath}")
            
            # Check if file exists
            if os.path.exists(result_filepath):
                print(f"  Result file exists")
                
                # Read and display first few lines
                with open(result_filepath, 'r') as f:
                    lines = f.readlines()
                    print(f"  File contains {len(lines)} lines")
                    print(f"  First 3 lines:")
                    for line in lines[:3]:
                        print(f"    {line.strip()}")
            else:
                print(f"  WARNING: Result file does not exist")
                
        except Exception as e:
            print(f"  run_calculate_dist failed with exception: {e}")
            
        # Test calculate_speed_dist_df function
        print("\nTesting calculate_speed_dist_df...")
        try:
            df = calculate_speed_dist_df()
            print(f"  calculate_speed_dist_df succeeded.")
            print(f"  DataFrame shape: {df.shape}")
            print(f"  Columns: {list(df.columns)}")
            
            # Display first few rows
            print(f"  First 3 rows:")
            for idx, row in df.head(3).iterrows():
                print(f"    {row.to_dict()}")
                
        except Exception as e:
            print(f"  calculate_speed_dist_df failed with exception: {e}")
            
        # Test with speed adjustment
        print("\nTesting with speed adjustment...")
        try:
            df = calculate_speed_dist_df(speed_adjustment=1.1)
            print(f"  Speed adjustment test succeeded.")
            print(f"  DataFrame shape: {df.shape}")
            
            # Check if avgSpeed values are adjusted
            original_df = calculate_speed_dist_df()
            if df['avgSpeed'].mean() > original_df['avgSpeed'].mean():
                print(f"  Speed adjustment correctly applied")
            else:
                print(f"  WARNING: Speed adjustment may not be correctly applied")
                
        except Exception as e:
            print(f"  Speed adjustment test failed with exception: {e}")
            
    except Exception as e:
        print(f"  road_avg_speed_fraction test failed: {e}")


def main():
    """Main test function."""
    print("Road Avg Speed Fraction Test")
    print("=" * 50)
    
    test_road_avg_speed_fraction()
    
    print("\n" + "=" * 50)
    print("Test completed.")


if __name__ == "__main__":
    main()