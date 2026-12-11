"""Prepare building-use, area, nightlight, and population inputs for v3."""

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd
import rasterio
from rasterstats import zonal_stats
from shapely.geometry import box

from ._classify_building_uses import (
    add_landuse_area_columns,
    calculate_building_areas,
    classify_building_from_pois,
    classify_buildings_by_area,
    match_poi_to_buildings,
    reclassify_buildings_from_EULUC,
)

ZONAL_CRS = "ESRI:102025"


def read_land_use(path, extent):
    land = gpd.read_file(path, bbox=extent)
    if land.crs is None:
        raise ValueError(f"{path} must declare its coordinate reference system")
    land = land.to_crs(4326)
    return land.loc[land.intersects(extent.iloc[0])].copy()


def classify_footprints(footprints, poi, culu_res, culu_com, culu_pub, euluc):
    buildings = gpd.read_file(footprints)
    if buildings.empty or buildings.crs is None:
        raise ValueError("Footprints must contain buildings and declare a coordinate reference system")
    buildings = buildings.to_crs(4326)
    points = pd.read_csv(poi, usecols=["lon", "lat", "full_type"])
    if points[["lon", "lat"]].isna().any().any():
        raise ValueError("POI coordinates must be present")
    pois = gpd.GeoDataFrame(points, geometry=gpd.points_from_xy(points.lon, points.lat), crs=4326)
    matches = match_poi_to_buildings(buildings, pois)
    buildings["bld_type"] = [
        classify_building_from_pois(matches[i]) if matches[i] else "未分类"
        for i in range(len(buildings))
    ]
    extent = gpd.GeoSeries([box(*buildings.total_bounds)], crs=4326)
    if buildings["bld_type"].isin(["其他", "未分类"]).any():
        residential = read_land_use(culu_res, extent)
        commercial = read_land_use(culu_com, extent)
        public = read_land_use(culu_pub, extent)
        buildings = add_landuse_area_columns(buildings, residential, commercial, public)
        buildings = classify_buildings_by_area(buildings)
    if buildings["bld_type"].eq("未分类").any():
        land_use = read_land_use(euluc, extent)
        land_use["Level2"] = pd.to_numeric(land_use["Level2"])
        buildings = reclassify_buildings_from_EULUC(buildings, land_use)
    return calculate_building_areas(buildings)


def add_raster_proxies(buildings, nightlight, population):
    """Sum the pixels touched by each footprint, as in the archived workflow."""
    required = {"bld_type", "floor_area", "all_area"}
    if buildings.empty or buildings.crs is None or not required.issubset(buildings.columns):
        raise ValueError("Classified footprints need a CRS and bld_type, floor_area, all_area")
    projected = buildings.to_crs(ZONAL_CRS)
    result = buildings.to_crs(4326).copy()
    for field, raster in (("DN", nightlight), ("Pop", population)):
        with rasterio.open(raster) as source:
            if source.crs != rasterio.crs.CRS.from_string(ZONAL_CRS):
                raise ValueError(f"{raster} must use {ZONAL_CRS}")
            pixels = source.read(1)
            transform = source.transform
        records = zonal_stats(
            projected.geometry, pixels, affine=transform, stats=["sum"], nodata=-9999, all_touched=True
        )
        result[field] = [record["sum"] if record["sum"] is not None else 0.0 for record in records]
    fields = ["bld_type", "floor_area", "all_area", "DN", "Pop", result.geometry.name]
    if "building_id" in result.columns:
        fields.insert(0, "building_id")
    return result[fields]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--footprints", type=Path, help="Building footprints with floor counts in floor")
    inputs.add_argument("--classified", type=Path, help="Footprints with bld_type, floor_area, and all_area")
    parser.add_argument("--poi", type=Path, help="AMap POI CSV with WGS84 lon, lat, and full_type")
    parser.add_argument("--culu-res", type=Path, help="2020 CULU residential polygons")
    parser.add_argument("--culu-com", type=Path, help="2020 CULU commercial polygons")
    parser.add_argument("--culu-pub", type=Path, help="2020 CULU institutional polygons")
    parser.add_argument("--euluc", type=Path, help="2018 EULUC polygons with Level2")
    parser.add_argument("--nightlight", type=Path, required=True, help="2021 VIIRS average vcmcfg in ESRI:102025")
    parser.add_argument("--population", type=Path, required=True, help="2020 WorldPop 100 m counts in ESRI:102025")
    parser.add_argument("--output", type=Path, required=True, help="Destination GeoPackage")
    args = parser.parse_args()
    classification_inputs = (args.poi, args.culu_res, args.culu_com, args.culu_pub, args.euluc)
    if args.footprints is not None and any(path is None for path in classification_inputs):
        parser.error("--footprints requires --poi, --culu-res, --culu-com, --culu-pub, and --euluc")
    if args.classified is not None and any(path is not None for path in classification_inputs):
        parser.error("Classification inputs apply to --footprints")
    sources = (*classification_inputs, args.classified, args.footprints, args.nightlight, args.population)
    if args.output.resolve() in {path.resolve() for path in sources if path is not None}:
        parser.error("The output path must differ from all input paths")
    if args.output.suffix.lower() != ".gpkg":
        parser.error("--output must be a GeoPackage (.gpkg)")
    if args.footprints is not None:
        buildings = classify_footprints(args.footprints, *classification_inputs)
    else:
        buildings = gpd.read_file(args.classified)
    result = add_raster_proxies(buildings, args.nightlight, args.population)
    result.to_file(args.output, layer="building_proxies", index=False)
    print(f"Prepared attributes for {len(result):,} buildings")


if __name__ == "__main__":
    main()
