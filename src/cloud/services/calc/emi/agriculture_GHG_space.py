#!/usr/bin/env python3
"""Calculate direct fuel CO2 from agriculture, forestry, livestock and fisheries.

Project: CEMIS (Community Emission Modeling Information System)
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import argparse
import json
from decimal import InvalidOperation
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import union_all

from .power_GHG import calculate_fuel_co2_t, nonnegative, read_csv


def calculate_agriculture_total_t(fuel_file):
    fields = ("fuel", "activity", "factor_10000_tco2_per_activity_unit")
    return calculate_fuel_co2_t(read_csv(Path(fuel_file), fields))


def to_wgs84(features):
    if features.crs is None:
        return features.set_crs(4326)
    return features.to_crs(4326)


def select_agricultural_land(boundary_file, landuse_file):
    """Select class 3 polygons within the study boundary from the source layer."""
    boundary = to_wgs84(gpd.read_file(boundary_file))
    city = union_all(boundary.geometry.array)
    if city.is_empty:
        raise ValueError("The administrative boundary must contain a geometry")

    source_crs = gpd.read_file(landuse_file, rows=0).crs or boundary.crs
    extent = tuple(boundary.to_crs(source_crs).total_bounds)
    land = to_wgs84(gpd.read_file(landuse_file, bbox=extent))
    return land.loc[land["gridcode"].eq(3) & land.geometry.within(city)].copy()


def allocate_agricultural_emissions(land, total_t, citywide_area=None):
    if land.empty:
        raise ValueError("No agricultural land polygons found")
    if not land.geometry.geom_type.isin(["Polygon", "MultiPolygon"]).all() or land.geometry.is_empty.any():
        raise ValueError("Agricultural land must contain nonempty polygon geometries")
    area = pd.to_numeric(land["area"])
    selected_area = area.sum()
    if not np.isfinite(area).all() or (area < 0).any() or not np.isfinite(selected_area) or selected_area <= 0:
        raise ValueError("Agricultural land must have finite, nonnegative areas with a positive sum")
    total_area = selected_area
    if citywide_area is not None:
        total_area = float(nonnegative(str(citywide_area)))
        if not np.isfinite(total_area) or total_area < selected_area:
            raise ValueError("Citywide area must be finite and at least the selected land area")

    result = to_wgs84(land.drop(columns=["gridcode"], errors="ignore")).copy()
    result["area_ratio"] = area / total_area
    result["tCO2"] = result["area_ratio"] * float(total_t)
    return result


def run_agriculture_case(fuel_file, land_file, output_file, boundary_file=None, normalization_file=None):
    """Calculate emissions from fuels and allocate them to selected agricultural land."""
    inputs = (fuel_file, land_file, boundary_file, normalization_file)
    if Path(output_file).resolve() in {Path(path).resolve() for path in inputs if path is not None}:
        raise ValueError("The output path must differ from all input paths")
    total_t = calculate_agriculture_total_t(fuel_file)
    if boundary_file is None:
        land = gpd.read_file(land_file)
    else:
        land = select_agricultural_land(boundary_file, land_file)
    citywide_area = None
    if normalization_file is not None:
        with Path(normalization_file).open(encoding="utf-8-sig") as source:
            normalization = json.load(source)
        if not isinstance(normalization, dict) or normalization.get("total_area_m2") is None:
            raise ValueError("Normalization parameters must contain total_area_m2")
        citywide_area = normalization["total_area_m2"]
    result = allocate_agricultural_emissions(land, total_t, citywide_area)
    result.to_file(output_file, index=False)
    return total_t, len(result)


def run_agriculture_ghg_calc(emission_agriculture, city_admin_file, input_landuse_file, output_file):
    """Allocate an explicit service total given in 10,000 tonnes of CO2."""
    if emission_agriculture is None:
        raise ValueError("An explicit annual agriculture total or fuel table is required")
    if Path(output_file).resolve() in {Path(city_admin_file).resolve(), Path(input_landuse_file).resolve()}:
        raise ValueError("The output path must differ from all input paths")
    total_t = nonnegative(str(emission_agriculture)) * 10_000
    land = select_agricultural_land(city_admin_file, input_landuse_file)
    result = allocate_agricultural_emissions(land, total_t)
    result.drop(columns="area_ratio").to_file(output_file, index=False)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fuels", type=Path, required=True, help="Fuel activities and emission factors CSV")
    parser.add_argument("--land", type=Path, required=True, help="Prepared agricultural land or source land use")
    parser.add_argument("--boundary", type=Path, help="City boundary for selecting class 3 from source land use")
    parser.add_argument("--normalization", type=Path, help="Citywide land area parameters for a subset")
    parser.add_argument("--output", type=Path, required=True, help="Destination for the annual spatial result")
    args = parser.parse_args()
    try:
        total, count = run_agriculture_case(args.fuels, args.land, args.output, args.boundary, args.normalization)
    except (OSError, KeyError, ValueError, InvalidOperation) as exc:
        parser.error(str(exc))
    print(f"Citywide annual agricultural fuel emissions: {total:,.2f} t CO2")
    print(f"Wrote allocation for {count:,} polygons")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

