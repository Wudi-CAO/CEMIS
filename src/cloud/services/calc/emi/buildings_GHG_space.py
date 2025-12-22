#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import geopandas as gpd
import time
import pandas as pd
import numpy as np


# 2021 Default emissions (10,000 tCO2)
DEFAULT_EMISSION_RESIDENTIAL = 449.311 # Residential-related total emissions
DEFAULT_EMISSION_COMMERCIAL = 133.902 # Commercial-related total emissions
DEFAULT_EMISSION_PUBLIC = 611.579 # Public-related total emissions

def normalize_column(series):
    """Normalize column data (min-max normalization)"""
    if series.max() == series.min():
        # Prevent division by zero error
        return pd.Series(np.ones(len(series)) / len(series), index=series.index)
    return (series - series.min()) / (series.max() - series.min())

def apply_large_building_adjustment(row, area_col, base_col='floor_area'):
    """
    Apply special rules for large buildings
    row: Single building data row
    area_col: Area column to use
    base_col: Base area column (used to determine large buildings)
    """
    if row[base_col] > 10000:  # Determine if base area is greater than 10000 m²
        return 1000  # Use 1000 m² as allocation area
    return row[area_col]

def run_buildings_ghg_calc(
    input_path,
    output_path,
    emission_residential=None,
    emission_commercial=None,
    emission_public=None,
):
    """
    Allocate carbon emissions to buildings
    
    Args:
        input_path (str): Input file path
        output_path (str): Output file path
        emission_residential (float, optional): Residential total emissions (10,000 tCO2)
        emission_commercial (float, optional): Commercial total emissions (10,000 tCO2)
        emission_public (float, optional): Public total emissions (10,000 tCO2)
    """
    print("="*50)
    print("Building Carbon Emission Allocation System (Area + Nighttime Lights + Population Factors)")
    print("="*50)
    
    # 1. Load building data
    print("Loading building data...")
    try:
        buildings = gpd.read_file(input_path)
        print(f"Successfully loaded! Building count: {len(buildings)}")
        
        # Ensure necessary columns exist
        required_cols = ['floor_area', 'all_area', 'bld_type', 'DN', 'Pop']
        missing_cols = [col for col in required_cols if col not in buildings.columns]
        if missing_cols:
            print(f"Error: Missing required columns: {', '.join(missing_cols)}")
            return False
    except Exception as e:
        print(f"Loading failed: {e}")
        return False
    
    # Handle missing values
    buildings['DN'] = buildings['DN'].fillna(0)
    buildings['Pop'] = buildings['Pop'].fillna(0)
    buildings['floor_area'] = buildings['floor_area'].fillna(0)
    buildings['all_area'] = buildings['all_area'].fillna(0)
    
    # 2. Initialize total emissions (unit: 10,000 tCO2)
    emission_residential = (
        DEFAULT_EMISSION_RESIDENTIAL if emission_residential is None else emission_residential
    )
    emission_commercial = (
        DEFAULT_EMISSION_COMMERCIAL if emission_commercial is None else emission_commercial
    )
    emission_public = (
        DEFAULT_EMISSION_PUBLIC if emission_public is None else emission_public
    )
    
    # Conversion factor: 10,000 tCO2 -> tCO2
    conversion_factor = 1e4
    
    # 3. Identify different categories of buildings
    print("\nIdentifying building types...")
    
    # Residential-related buildings
    res_related = buildings['bld_type'].isin(['Residential', 'Mixed Commercial-Residential', 'Mixed Public-Residential'])
    res_count = res_related.sum()
    print(f"Residential-related building count: {res_count}")
    
    # Commercial-related buildings
    com_related = buildings['bld_type'].isin(['Commercial', 'Mixed Commercial-Residential', 'Mixed Commercial-Public'])
    com_count = com_related.sum()
    print(f"Commercial-related building count: {com_count}")
    
    # Public-related buildings
    pub_related = buildings['bld_type'].isin(['Public', 'Mixed Public-Residential', 'Mixed Commercial-Public'])
    pub_count = pub_related.sum()
    print(f"Public-related building count: {pub_count}")
    
    # Other buildings
    other_related = buildings['bld_type'].isin(['Other', 'Unclassified']) 
    other_count = other_related.sum()
    print(f"Other building types count: {other_count}")
    
    # 4. Multi-factor emission allocation
    print("\nPerforming multi-factor emission allocation...")
    
    # Initialize emission column
    buildings['tCO2'] = 0.0
    
    # Helper function: Allocate emissions for a specific category
    def assign_emission_by_category(related_mask, area_col, emission_total):
        """
        Dual-factor emission allocation
        related_mask: Boolean mask indicating related buildings
        area_col: Area column used for allocation
        emission_total: Emission total for this category (10,000 tons CO2)
        """
        if not any(related_mask):
            return
        
        # Filter related buildings
        cat_buildings = buildings[related_mask].copy()
        
        # Apply special rules for large buildings
        cat_buildings['adjusted_area'] = cat_buildings.apply(
            lambda row: apply_large_building_adjustment(row, area_col), 
            axis=1
        )
        
        # Normalize processing
        cat_buildings['area_norm'] = normalize_column(cat_buildings['adjusted_area'])
        cat_buildings['DN_norm'] = normalize_column(cat_buildings['DN'])
        cat_buildings['Pop_norm'] = normalize_column(cat_buildings['Pop'])
        
        # Calculate dual-factor weights (area + nighttime lights)
        cat_buildings['weight'] = cat_buildings['area_norm'] + cat_buildings['DN_norm'] + cat_buildings['Pop_norm']
        
        # Handle zero weights (prevent division by zero)
        total_weight = cat_buildings['weight'].sum()
        if total_weight <= 0:
            # If weight is zero, use area allocation as fallback
            print("Using area allocation")
            cat_buildings['weight'] = cat_buildings['adjusted_area'] / cat_buildings['adjusted_area'].sum()
        else:
            print("Using area, nighttime lights, and population allocation")
            cat_buildings['weight'] = cat_buildings['weight'] / total_weight
        
        # Calculate and allocate emissions
        emission_tco2 = emission_total * conversion_factor
        cat_buildings['cat_emission'] = emission_tco2 * cat_buildings['weight']
        
        # Fill results back to original data
        buildings.loc[related_mask, 'tCO2'] += cat_buildings['cat_emission']
    
    # Allocate residential-related emissions
    assign_emission_by_category(res_related, 'all_area', emission_residential)
    
    # Allocate commercial-related emissions
    assign_emission_by_category(com_related, 'floor_area', emission_commercial)
    
    # Allocate public-related emissions
    assign_emission_by_category(pub_related, 'floor_area', emission_public)
    
    # Set other building emissions to 0
    buildings.loc[other_related, 'tCO2'] = 0
    
    # Round and format
    buildings['tCO2'] = buildings['tCO2'].round(5)
    
    # 5. Calculate and verify emission allocation
    print("\nVerifying emission allocation results...")
  
    # Calculate total allocated amount
    total_assigned = buildings['tCO2'].sum() / conversion_factor
    total_orig = emission_residential + emission_commercial + emission_public
    
    print(f"Total allocated: {total_assigned:.3f} 10,000 tons CO2 (Original total: {total_orig} 10,000 tons CO2)")
    
    # 6. Save results
    print(f"\nSaving results to: {output_path}")
    try:
        buildings.to_file(output_path)
        print("Save successful!")
        return True
    except Exception as e:
        print(f"Save failed: {e}")
        # Try saving in another format
        try:
            alt_path = output_path.replace(".shp", ".geojson")
            print(f"Trying to save as GeoJSON format: {alt_path}")
            buildings.to_file(alt_path, driver="GeoJSON")
            print("Save successful!")
            return True
        except Exception as e:
            print(f"GeoJSON save failed: {e}")
            return False