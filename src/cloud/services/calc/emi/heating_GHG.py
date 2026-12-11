#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import argparse
import math
from pathlib import Path

import pandas as pd

from .power_GHG import calculate_fuel_co2_t, read_csv


PROXY_FIELDS = ("F_AREA", "DN", "Pop")
REPRESENTATIVE_FIELDS = ("REPRESENTATIVE_AREA", "REPRESENTATIVE_DN", "REPRESENTATIVE_Pop")


def calculate_heating_total_t(fuel_file):
    """Calculate the citywide annual heating total in tonnes of CO2."""
    fuels = read_csv(Path(fuel_file), ("fuel", "activity", "factor_10000_tco2_per_activity_unit"))
    return calculate_fuel_co2_t(fuels)


def normalize_column(series):
    """Normalize column data to [0,1] range"""
    min_val = series.min()
    max_val = series.max()
    # Handle case where all values are the same
    if min_val == max_val:
        return series * 0 + 0.5
    return (series - min_val) / (max_val - min_val)


def run_heating_ghg_calc(input_file, output_file, emission_heating=None, *, fuel_file=None):
    """
    Execute heating sector GHG calculation
    
    Args:
        input_file (str): Input CSV file path
        output_file (str): Output CSV file path
        emission_heating (float, optional): Upstream total in 10,000 tCO2 for existing callers
        fuel_file (str, optional): Fuel activity and factors CSV
    """
    if (fuel_file is None) == (emission_heating is None):
        raise ValueError("Supply exactly one of fuel_file or an upstream emission_heating total")
    input_paths = {Path(input_file).resolve()}
    if fuel_file is not None:
        input_paths.add(Path(fuel_file).resolve())
        annual_total = calculate_heating_total_t(fuel_file)
    else:
        annual_total = float(emission_heating) * 10_000
    if Path(output_file).resolve() in input_paths:
        raise ValueError("The output path must differ from all input paths")

    df = pd.read_csv(input_file)
    allocate_heating_emissions(df, annual_total).to_csv(output_file, encoding='utf-8', index=False)
    print("Carbon emission allocation completed, results saved to", output_file)
    return True


def allocate_heating_emissions(df, annual_total_t):
    """Allocate the annual heating total with the study's citywide weights."""
    annual_total_t = float(annual_total_t)
    if not math.isfinite(annual_total_t) or annual_total_t < 0:
        raise ValueError("The annual heating total must be finite and nonnegative")
    df['area_norm'] = normalize_column(df['REPRESENTATIVE_AREA'])
    df['DN_norm'] = normalize_column(df['REPRESENTATIVE_DN'])
    df['Pop_norm'] = normalize_column(df['REPRESENTATIVE_Pop'])
    df['weight'] = df['area_norm'] + df['DN_norm'] + df['Pop_norm']
    total_weight = df['weight'].sum()
    df['tCO2'] = df['weight'] / total_weight * annual_total_t
    return df


def build_representative_points(boiler_file, parcel_file):
    """Match boilers to parcels and add centroids for unmatched parcels."""
    import geopandas as gpd
    import numpy as np
    from scipy.spatial import cKDTree

    boilers = pd.read_csv(boiler_file)
    if boilers.empty or boilers["boiler_id"].isna().any() or boilers["boiler_id"].duplicated().any():
        raise ValueError("Expected nonempty, unique boiler IDs")
    boiler_xy = boilers[["longitude", "latitude"]].to_numpy(dtype=float)
    if not np.isfinite(boiler_xy).all():
        raise ValueError("Boiler coordinates must be finite")
    boiler_points = gpd.GeoSeries(gpd.points_from_xy(*boiler_xy.T), crs=4326).to_crs(32650)

    parcels = gpd.read_file(parcel_file).set_index("parcel_row", verify_integrity=True).sort_index()
    if not np.array_equal(parcels.index, np.arange(len(parcels))):
        raise ValueError("parcel_row must contain the complete zero-based sequence before area filtering")
    parcels = parcels.to_crs(32650)
    parcels = parcels.loc[parcels["F_AREA"] >= 3000]
    if parcels.empty or not np.isfinite(parcels.loc[:, PROXY_FIELDS].to_numpy(dtype=float)).all():
        raise ValueError("Expected eligible parcels with finite proxy attributes")

    centroids = parcels.geometry.centroid
    tree = cKDTree(np.column_stack((centroids.x, centroids.y)))
    _, positions = tree.query(np.column_stack((boiler_points.x, boiler_points.y)))
    matched = parcels.iloc[positions]
    shared_values = matched.loc[:, PROXY_FIELDS].to_numpy() / np.bincount(positions)[positions, None]

    retained = ~parcels.index.isin(matched.index)
    proxies = parcels.loc[retained]
    geometry = pd.concat([boiler_points, centroids.loc[retained]], ignore_index=True).to_crs(4326)
    points = pd.DataFrame(
        np.vstack([shared_values, proxies.loc[:, PROXY_FIELDS].to_numpy()]),
        columns=REPRESENTATIVE_FIELDS,
    )
    points.insert(0, "Heating_ID", [f"H_{i}" for i in range(1, len(points) + 1)])
    points.insert(1, "Lon", geometry.x)
    points.insert(2, "Lat", geometry.y)
    points["source_type"] = ["boiler"] * len(boilers) + ["parcel_centroid"] * len(proxies)
    points["boiler_id"] = boilers["boiler_id"].reindex(points.index).fillna("")
    points["parcel_row"] = np.concatenate([matched.index, proxies.index])
    return points


def main():
    parser = argparse.ArgumentParser(description="Reproduce the Beijing 2021 annual heating inventory.")
    parser.add_argument("--fuels", type=Path, required=True)
    parser.add_argument("--boilers", type=Path, required=True)
    parser.add_argument("--parcels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.resolve() in {p.resolve() for p in (args.fuels, args.boilers, args.parcels)}:
            raise ValueError("The output path must differ from all input paths")
        annual_total = calculate_heating_total_t(args.fuels)
        points = build_representative_points(args.boilers, args.parcels)
        result = allocate_heating_emissions(points, annual_total)
        result.to_csv(args.output, encoding="utf-8", index=False)
    except (OSError, ValueError, ArithmeticError, KeyError) as exc:
        parser.error(str(exc))
    print(f"Annual heating emissions from fuel inputs: {annual_total:,.2f} t CO2")
    print(f"Spatial allocation: {result['tCO2'].sum():,.2f} t CO2 across {len(result):,} points")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
