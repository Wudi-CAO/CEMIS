#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import geopandas as gpd
import numpy as np
import re
import os
from shapely.strtree import STRtree
from shapely.prepared import prep

# ------------------------------
# Utility function: Parse capital strings
# ------------------------------
def parse_capital(capital_str):
    """
    Parse capital strings, extract numeric parts (ignoring units)
    """
    if pd.isnull(capital_str) or capital_str == '':
        return np.nan
    
    # Try to extract numeric part (may contain comma separators) and units
    match = re.search(r'([\d,]+\.?\d*)', capital_str)
    if not match:
        return np.nan
    
    # Extract numeric value
    num_str = match.group(1)
    
    try:
        return float(num_str)
    except ValueError:
        return np.nan

# ------------------------------
# Utility function: Remove duplicate enterprise points
# ------------------------------
def remove_duplicates(companies_df):
    """
    Rules:
    1. Same latitude and longitude (3 decimal places)
    2. Within-group enterprises prioritized by paid-in capital (when available)
    3. If any enterprise in the group lacks paid-in capital, sort all by registered capital
    4. If all missing, retain first occurrence record
    """
    # Prepare data
    df = companies_df.copy()
       
    # Create rounded latitude and longitude columns
    df['lat_rnd'] = df['Latitude84'].round(4)
    df['lon_rnd'] = df['Longitude84'].round(4)
    
    # Parse capital columns
    df['Registered Capital_parsed'] = df['Registered Capital'].apply(parse_capital)
    df['Paid-in Capital_parsed'] = df['Paid-in Capital'].apply(parse_capital)
    
    # Store deduplicated results
    dedup_dfs = []
    
    for (lat, lon), group in df.groupby(['lat_rnd', 'lon_rnd']):
        # ===== Handle single point case =====
        if len(group) == 1:
            dedup_dfs.append(group)
            continue
        
        # Case 1: All enterprises have paid-in capital
        if group['Paid-in Capital_parsed'].notna().all():
            sorted_group = group.sort_values('Paid-in Capital_parsed', ascending=False)
        
        # Case 2: Some enterprises lack paid-in capital (at least one in group has none)
        elif group['Paid-in Capital_parsed'].isna().any():
            # Sort by registered capital (missing values last)
            sorted_group = group.sort_values('Registered Capital_parsed', 
                                           ascending=False, 
                                           na_position='last')
        
        # Case 3: All capital information missing
        else:
            sorted_group = group.sort_index()  # Sort by original order
        
        # Take first record after sorting
        dedup_dfs.append(sorted_group.iloc[[0]])
    
    # Merge all results
    result = pd.concat(dedup_dfs, ignore_index=True)
    
    # Delete temporary columns
    return result.drop(columns=['lat_rnd', 'lon_rnd'])

# ------------------------------
# Spatial matching: Enterprises to industrial plots
# ------------------------------
def spatial_match(companies_gdf, land_gdf, buffer_dist=50):
    """
    Efficiently match enterprise points to industrial plots (using STRtree and batch processing)
    """
    # Add unique IDs
    land_gdf = land_gdf.copy()
    land_gdf['land_id'] = np.arange(len(land_gdf))
    
    # Build STRtree and prepare geometries
    print("Building spatial index...")
    land_geoms = land_gdf.geometry.tolist()
    land_tree = STRtree(land_geoms)
    prepared_lands = [prep(geom) for geom in land_geoms]
    
    # Initialize result columns
    companies = companies_gdf.copy()
    companies['land_id'] = -1
    companies['distance'] = -1.0
    companies['match_type'] = "Unmatched"
    
    # Get all enterprise points
    points = companies.geometry.tolist()
    indices = companies.index.tolist()
    
    # Phase 1: Exact matching (point inside or on boundary of polygon)
    print("Phase 1: Exact matching...")
    for i, point in enumerate(points):
        # Use prepared geometries to accelerate queries
        for land_idx in land_tree.query(point):
            if prepared_lands[land_idx].contains(point) or prepared_lands[land_idx].touches(point):
                companies.at[indices[i], 'land_id'] = land_gdf.iloc[land_idx]['land_id']
                companies.at[indices[i], 'distance'] = 0
                companies.at[indices[i], 'match_type'] = "Exact Match"
                break
    
    # Phase 2: Buffer matching (batch processing)
    print("Phase 2: Buffer matching...")
    unmatched = companies[companies['land_id'] == -1]
    
    # Batch create buffers
    buffered_points = [point.buffer(buffer_dist) for point in unmatched.geometry]
    
    # Batch query candidate plots
    for i, (idx, row) in enumerate(unmatched.iterrows()):
        point = row.geometry
        buffer_geom = buffered_points[i]
        
        # Query all possible plots
        candidate_indices = land_tree.query(buffer_geom)
        
        min_dist = float('inf')
        closest_land_id = None
        
        for land_idx in candidate_indices:
            land_geom = land_geoms[land_idx]
            dist = point.distance(land_geom)
            
            if dist < min_dist and dist <= buffer_dist:
                min_dist = dist
                closest_land_id = land_gdf.iloc[land_idx]['land_id']
        
        if closest_land_id is not None:
            companies.at[idx, 'land_id'] = closest_land_id
            companies.at[idx, 'distance'] = min_dist
            companies.at[idx, 'match_type'] = "Buffer Match"
    
    # Filter before returning: only keep successfully matched enterprises (land_id >= 0)
    matched_companies = companies[companies['land_id'] >= 0]
    
    return matched_companies, land_gdf

# ------------------------------
# Create virtual enterprise points
# ------------------------------
def create_virtual_enterprises(companies, land_gdf):
    """
    Create virtual enterprise points for plots that didn't match any enterprise
    """
    # Get matched plot IDs (exclude unmatched -1)
    matched_land_ids = companies['land_id'].unique()
    
    # Identify unmatched plots
    unmatched_lands = land_gdf[~land_gdf['land_id'].isin(matched_land_ids)]
    
    if unmatched_lands.empty:
        return companies
    
    # Create virtual enterprises
    virtual_entries = []
    for _, land in unmatched_lands.iterrows():
        centroid = land.geometry.centroid
        
        virtual_entry = {
            'Enterprise Name': f"Representative Enterprise_{land['land_id']}",
            'Enterprise Type': 'Industrial Manufacturing',
            'Operating Status': 'N/A',
            'Province': 'N/A',
            'City': 'N/A',
            'District': 'N/A',
            'Industry': 'N/A',
            'Primary Industry Category': 'N/A',
            'Secondary Industry Category': 'N/A',
            'Tertiary Industry Category': 'N/A',
            'Longitude84': centroid.x,
            'Latitude84': centroid.y,
            'Registered Capital': np.nan,
            'Paid-in Capital': np.nan,
            'land_id': land['land_id'],
            'geometry': centroid
        }
        virtual_entries.append(virtual_entry)
    
    # Merge with original enterprise data
    virtual_gdf = gpd.GeoDataFrame(virtual_entries, geometry='geometry', crs=companies.crs)
    return pd.concat([companies, virtual_gdf], ignore_index=True)

# ------------------------------
# Allocate carbon emissions
# ------------------------------
def capital_shares(group):
    """Return the study's within-parcel allocation fractions."""
    paid = group["Paid-in Capital_parsed"]
    if paid.notna().all():
        factors = paid.to_numpy(dtype=float)
    else:
        registered = group["Registered Capital_parsed"]
        factors = registered.fillna(registered.min()).to_numpy(dtype=float)
    total = factors.sum()
    if not np.isfinite(total) or total == 0:
        return np.full(len(group), 1 / len(group))
    return factors / total


def allocate_emissions(companies, land_gdf):
    """Allocate precomputed parcel emissions for existing service callers."""
    companies = companies.copy()
    companies["tCO2"] = np.nan
    for name in ("Registered Capital", "Paid-in Capital"):
        companies[f"{name}_parsed"] = companies[name].map(parse_capital)

    parcel_emissions = land_gdf.set_index("land_id")["tCO2"]
    for land_id, group in companies.groupby("land_id"):
        companies.loc[group.index, "tCO2"] = parcel_emissions.loc[land_id] * capital_shares(group)
    return companies


def run_industry_ghg_calc(companies_file, landuse_file, output_file):
    """
    Execute industrial sector GHG calculation
    
    Args:
        companies_file (str): Enterprise registration information file path
        landuse_file (str): Land-use parcel file with pre-allocated tCO2 (derived from nighttime lights, area, etc.)
        output_file (str): Output file path
    """
    try:
        # 1. Read industrial plot data
        print("Step 1: Reading industrial plot data...")
        land_gdf = gpd.read_file(landuse_file)
        
        # Convert coordinate system
        if land_gdf.crs != "EPSG:32650":
            land_gdf = land_gdf.to_crs("EPSG:32650")
        
        # 2. Read enterprise information and deduplicate
        print("Step 2: Reading and preprocessing enterprise data...")
        # Define all possible null value representations
        na_values = ["\\N", "NULL", "null", "NA", "N/A", "", "NaN", "nan", "None", "none"]
        
        # Read CSV, converting all possible null values to NaN
        companies_df = pd.read_csv(
            companies_file,
            na_values=na_values,
            keep_default_na=True  # Include pandas default NaN values
        )

        # Process only enterprise points with overlapping latitudes and longitudes
        print("Deduplication in progress...")
        dedup_df = remove_duplicates(companies_df)
        print(f"Original enterprise count: {len(companies_df)}, After deduplication: {len(dedup_df)}")
        
        # Create GeoDataFrame
        gdf = gpd.GeoDataFrame(
            dedup_df,
            geometry=gpd.points_from_xy(dedup_df['Longitude84'], dedup_df['Latitude84']),
            crs="EPSG:4326"
        )
        companies_gdf = gdf.to_crs(land_gdf.crs)
        
        # 3. Spatial matching
        print("Step 3: Spatially matching enterprises to plots...")
        matched_gdf, land_gdf = spatial_match(companies_gdf, land_gdf, 50)
        
        # 4. Process unmatched plots
        print("Step 4: Processing unmatched plots...")
        all_companies = create_virtual_enterprises(matched_gdf, land_gdf)
        print(f"Total enterprises after processing: {len(all_companies)}")
        
        # 5. Carbon emission allocation
        print("Step 5: Allocating carbon emissions...")
        final_companies = allocate_emissions(all_companies, land_gdf)
        
        # 6. Save results
        print("Step 6: Saving results...")
        final_companies = final_companies.to_crs("EPSG:4326")
        final_companies['Longitude84'] = final_companies.geometry.x
        final_companies['Latitude84'] = final_companies.geometry.y
        
        # Select output columns
        output_cols = [
            "Enterprise Name", "Enterprise Type", "Operating Status", "Registered Capital","Paid-in Capital","Province", "City", 
            "District", "Industry", "Primary Industry Category", "Secondary Industry Category", 
            "Tertiary Industry Category", "Longitude84", "Latitude84", "tCO2"
        ]
        
        # Save
        final_companies[output_cols].to_csv(
            output_file, 
            index=False,
            encoding='utf-8-sig'
        )
        
        print(f"Processing completed! Results saved to {output_file}")
        return True
        
    except Exception as e:
        print(f"Error during industrial carbon emission spatial allocation: {e}")
        return False