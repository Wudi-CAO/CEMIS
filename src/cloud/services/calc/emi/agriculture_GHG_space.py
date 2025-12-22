#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import geopandas as gpd
import os


DEFAULT_EMISSION_AGRICULTURE = 14.626  # 10,000 tCO2, 2021 Beijing


def run_agriculture_ghg_calc(
    emission_agriculture,
    city_admin_file,
    input_landuse_file,
    output_file,
):
    """
    Execute agricultural sector GHG calculation
    
    Args:
        emission_agriculture (float): Total agricultural emissions (10,000 tCO2)
        city_admin_file (str): Administrative division data file path
        input_landuse_file (str): Land use data file path
        output_file (str): Output file path
    """
    
    if emission_agriculture is None:
        emission_agriculture = DEFAULT_EMISSION_AGRICULTURE
    if not city_admin_file:
        raise ValueError("Administrative division file path is required")

    # Final result coordinate system (WGS 84)
    OUTPUT_CRS = "EPSG:4326"
    
    try:
        # Step 1: Read administrative division data
        print("Reading administrative division data...")
        city_admin = gpd.read_file(city_admin_file)
        
        # Step 2: Prepare target city boundary and convert to WGS84 if necessary
        print("Preparing target city boundary...")
        if len(city_admin) == 0:
            raise ValueError("Target administrative region not found")
        city_gdf = city_admin.copy()
        
        # Convert to projection
        if city_gdf.crs is None:
            city_gdf = city_gdf.set_crs("EPSG:4326")
        elif city_gdf.crs != "EPSG:4326":
            print(f"Converting administrative boundary CRS: {city_gdf.crs} → EPSG:4326")
            city_gdf = city_gdf.to_crs("EPSG:4326")
                
        city_geom = city_gdf.geometry.union_all()
        
        # Step 3: Read land use data and convert to same UTM projection
        print("Reading land use data...")
        landuse_gdf = gpd.read_file(input_landuse_file)

        if landuse_gdf.crs is None:
            landuse_gdf = landuse_gdf.set_crs("EPSG:4326")
        elif landuse_gdf.crs != "EPSG:4326":
            print(f"Converting land data CRS: {landuse_gdf.crs} → EPSG:4326")
            landuse_gdf = landuse_gdf.to_crs("EPSG:4326")
        
        # Step 4: Extract agricultural land features within the target city (gridcode=3)
        print("Extracting agricultural land features within target city...")
        # Spatial filtering: Select features within the target administrative boundaries
        within_mask = landuse_gdf.geometry.within(city_geom)
        agri_mask = (landuse_gdf["gridcode"] == 3) & within_mask
        agri_gdf = landuse_gdf[agri_mask].copy()
        
        # Verify if agricultural land is found
        if len(agri_gdf) == 0:
            raise ValueError("No agricultural land features found within the target administrative region (gridcode=3)")
        
        # Calculate total area
        total_area = agri_gdf['area'].sum()
        
        # Add area ratio column (allocation factor)
        agri_gdf['area_ratio'] = agri_gdf['area'] / total_area
        
        # Step 6: Allocate carbon emissions
        print("Allocating carbon emissions...")
        # Convert 10,000 tCO2 to tCO2 
        emission_agriculture_t = emission_agriculture * 10000
        
        # Calculate emissions for each polygon (kg)
        agri_gdf['tCO2'] = agri_gdf['area_ratio'] * emission_agriculture_t

        
        # Step 7: Convert coordinate system to WGS 84 (EPSG:4326)
        print(f"Converting results to target coordinate system ({OUTPUT_CRS})...")
        final_gdf = agri_gdf.to_crs(OUTPUT_CRS)
        
        # Step 8: Save results (WGS84 coordinate system)
        print("Saving results...")
        # Remove intermediate calculation columns
        final_gdf = final_gdf.drop(columns=['gridcode', 'area_ratio'])
        final_gdf.to_file(output_file, encoding='utf-8')
        
        # Print summary statistics
        print("\n" + "="*40)
        print("Allocation Results Summary")
        print("="*40)
        print(f"Number of agricultural land features within target city: {len(final_gdf)}")
        print(f"Total agricultural land area within target city: {total_area:,.3f} square meters")
        print(f"Total allocated emissions: {emission_agriculture_t:,.3f} tCO2")
        print(f"Average emission density: {emission_agriculture_t * 1000 / total_area:,.3f} kg/m²")
        print(f"Minimum emission: {agri_gdf['tCO2'].min():.3f} t")
        print(f"Maximum emission: {agri_gdf['tCO2'].max():.3f} t")
        print(f"Results successfully saved to: {os.path.abspath(output_file)}")
        print("-"*40)
        
        print(f"Agricultural carbon emission spatial allocation completed, results saved to: {output_file}")
        return True
        
    except Exception as e:
        print(f"Error during agricultural carbon emission spatial allocation: {e}")
        return False