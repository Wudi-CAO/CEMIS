#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import os


DEFAULT_HEATING_EMISSION = 1314.936  # 10,000 tCO2

def normalize_column(series):
    """Normalize column data to [0,1] range"""
    min_val = series.min()
    max_val = series.max()
    # Handle case where all values are the same
    if min_val == max_val:
        return series * 0 + 0.5
    return (series - min_val) / (max_val - min_val)


def run_heating_ghg_calc(input_file, output_file, emission_heating=None):
    """
    Execute heating sector GHG calculation
    
    Args:
        input_file (str): Input CSV file path
        output_file (str): Output CSV file path
        emission_heating (float, optional): Total heating emissions (10,000 tCO2)
    """
    # 1. Read data
    df = pd.read_csv(input_file)

    # 2. Normalize land area, nighttime light values, and population
    df['area_norm'] = normalize_column(df['REPRESENTATIVE_AREA'])
    df['DN_norm'] = normalize_column(df['REPRESENTATIVE_DN'])
    df['Pop_norm'] = normalize_column(df['REPRESENTATIVE_Pop'])

    # 3. Calculate allocation coefficient (sum of normalized values)
    df['weight'] = df['area_norm'] + df['DN_norm'] + df['Pop_norm']

    # 4. Allocate total carbon emissions 
    emission_10000_tco2 = (
        DEFAULT_HEATING_EMISSION if emission_heating is None else emission_heating
    )
    total_emission_tco2 = emission_10000_tco2 * 10000

    # Calculate carbon emissions for each plot
    total_weight = df['weight'].sum()
    df['tCO2'] = df['weight'] / total_weight * total_emission_tco2

    # 5. Save results
    df.to_csv(output_file, encoding='utf-8', index=False)
    
    print("Carbon emission allocation completed, results saved to", output_file)
    
    return True