#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import geopandas as gpd
import os


def run_agriculture_ghg_calc(beijing_admin_file, input_landuse_file, output_file):
    """
    Execute agricultural sector GHG calculation
    
    Args:
        beijing_admin_file (str): Beijing administrative division data file path
        input_landuse_file (str): Land use data file path
        output_file (str): Output file path
    """
    
    # Total carbon emissions (10,000 tCO2) - Beijing, 2021
    total_emission = 14.626  
    # Final result coordinate system (WGS 84)
    OUTPUT_CRS = "EPSG:4326"
    
    try:
        # Step 1: Read Beijing administrative division data
        print("Reading Beijing administrative division data...")
        beijing_admin = gpd.read_file(beijing_admin_file)
        
        # Step 2: Extract Beijing boundary range and convert to UTM projection
        print("Extracting Beijing boundary range...")
        beijing_mask = beijing_admin["Province"] == "Beijing"
        beijing_gdf = beijing_admin[beijing_mask].copy()
        
        # Verify if Beijing boundary is found
        if len(beijing_gdf) == 0:
            raise ValueError("Beijing administrative region not found")
        
        # Convert to projection
        if beijing_gdf.crs is None:
            beijing_gdf = beijing_gdf.set_crs("EPSG:4326")
        elif beijing_gdf.crs != "EPSG:4326":
            print(f"Converting administrative boundary CRS: {beijing_gdf.crs} → EPSG:4326")
            beijing_gdf = beijing_gdf.to_crs("EPSG:4326")
                
        beijing_geom = beijing_gdf.geometry.union_all()
        
        # Step 3: Read land use data and convert to same UTM projection
        print("Reading land use data...")
        landuse_gdf = gpd.read_file(input_landuse_file)

        if landuse_gdf.crs is None:
            landuse_gdf = landuse_gdf.set_crs("EPSG:4326")
        elif landuse_gdf.crs != "EPSG:4326":
            print(f"Converting land data CRS: {landuse_gdf.crs} → EPSG:4326")
            landuse_gdf = landuse_gdf.to_crs("EPSG:4326")
        
        # Step 4: Extract agricultural land features within Beijing (gridcode=3)
        print("Extracting agricultural land features within Beijing...")
        # Spatial filtering: Select features within Beijing administrative boundaries
        within_mask = landuse_gdf.geometry.within(beijing_geom)
        agri_mask = (landuse_gdf["gridcode"] == 3) & within_mask
        agri_gdf = landuse_gdf[agri_mask].copy()
        
        # Verify if agricultural land is found
        if len(agri_gdf) == 0:
            raise ValueError("No agricultural land features found within Beijing administrative region (gridcode=3)")
        
        # Calculate total area
        total_area = agri_gdf['area'].sum()
        
        # Add area ratio column (allocation factor)
        agri_gdf['area_ratio'] = agri_gdf['area'] / total_area
        
        # Step 6: Allocate carbon emissions
        print("Allocating carbon emissions...")
        # Convert 10,000 tCO2 to tCO2 
        total_emission_t = total_emission * 10000
        
        # Calculate emissions for each polygon (kg)
        agri_gdf['tCO2'] = agri_gdf['area_ratio'] * total_emission_t

        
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
        print(f"Number of agricultural land features within Beijing: {len(final_gdf)}")
        print(f"Total agricultural land area in Beijing: {total_area:,.3f} square meters")
        print(f"Total allocated emissions: {total_emission_t:,.3f} tCO2")
        print(f"Average emission density: {total_emission_t * 1000 / total_area:,.3f} kg/m²")
        print(f"Minimum emission: {agri_gdf['tCO2'].min():.3f} t")
        print(f"Maximum emission: {agri_gdf['tCO2'].max():.3f} t")
        print(f"Results successfully saved to: {os.path.abspath(output_file)}")
        print("-"*40)
        
        print(f"Agricultural carbon emission spatial allocation completed, results saved to: {output_file}")
        return True
        
    except Exception as e:
        print(f"Error during agricultural carbon emission spatial allocation: {e}")
        return False