"""Prepare industrial parcel attributes and matched enterprise shares."""

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd
import rasterio
from rasterstats import zonal_stats

from .industry_GHG_space import capital_shares, remove_duplicates, spatial_match


REGISTRY_COLUMNS = {
    "经度84": "Longitude84",
    "纬度84": "Latitude84",
    "注册资本": "Registered Capital",
    "实缴资本": "Paid-in Capital",
}
ZONAL_CRS = "ESRI:102025"


def prepare_parcels(landuse_file, nightlight_file):
    parcels = gpd.read_file(landuse_file)
    if nightlight_file is None:
        return parcels[["area", "DN", "geometry"]].rename(columns={"DN": "nightlight"}).to_crs(32650)
    parcels = parcels[["area", "geometry"]]
    with rasterio.open(nightlight_file) as source:
        if source.crs != rasterio.crs.CRS.from_string(ZONAL_CRS):
            raise ValueError(f"Prepare the Beijing nightlight raster in {ZONAL_CRS} first")
        statistics = zonal_stats(
            parcels.to_crs(ZONAL_CRS).geometry,
            source.read(1),
            affine=source.transform,
            stats=["sum"],
            nodata=-9999,
            all_touched=True,
        )
    parcels["nightlight"] = [item["sum"] or 0.0 for item in statistics]
    return parcels.to_crs(32650)


def prepare_enterprises(enterprise_file, parcels):
    """Match registry points with the archived deduplication and 50 m rules."""
    columns = set(REGISTRY_COLUMNS) | set(REGISTRY_COLUMNS.values())
    registry = pd.read_csv(
        enterprise_file, usecols=lambda name: name in columns, na_values=["\\N", "none"],
    ).rename(columns=REGISTRY_COLUMNS)
    registry = registry[list(REGISTRY_COLUMNS.values())]
    deduplicated = remove_duplicates(registry)
    geometry = gpd.points_from_xy(deduplicated.Longitude84, deduplicated.Latitude84)
    enterprises = gpd.GeoDataFrame(deduplicated, geometry=geometry, crs=4326).to_crs(parcels.crs)
    matched, parcels = spatial_match(enterprises, parcels)

    enterprise_points = matched.to_crs(4326).geometry
    enterprise_rows = pd.DataFrame({
        "land_id": matched.land_id,
        "longitude": enterprise_points.x,
        "latitude": enterprise_points.y,
    })
    enterprise_rows["capital_share"] = 0.0
    for _, group in matched.groupby("land_id"):
        enterprise_rows.loc[group.index, "capital_share"] = capital_shares(group)
    centroids = parcels.geometry.centroid.to_crs(4326)
    parcel_rows = pd.DataFrame({
        "land_id": parcels.land_id,
        "longitude": centroids.x,
        "latitude": centroids.y,
        "area": parcels["area"],
        "nightlight": parcels["nightlight"],
    })
    return parcel_rows, enterprise_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--land-use", type=Path, required=True, help="Beijing industrial polygons with the source area field")
    parser.add_argument(
        "--nightlight", type=Path,
        help="Prepared Beijing nightlight raster in ESRI:102025. With no raster, read the parcel DN field.",
    )
    parser.add_argument("--registry", type=Path, required=True, help="Enterprise registry CSV with WGS84 coordinates and capital")
    parser.add_argument("--parcels-output", type=Path, required=True)
    parser.add_argument("--enterprises-output", type=Path, required=True)
    args = parser.parse_args()
    inputs = {file.resolve() for file in (args.land_use, args.nightlight, args.registry) if file is not None}
    outputs = {args.parcels_output.resolve(), args.enterprises_output.resolve()}
    if len(outputs) != 2 or outputs & inputs:
        parser.error("The two output paths must be distinct and differ from the input paths")

    parcels = prepare_parcels(args.land_use, args.nightlight)
    parcel_rows, enterprise_rows = prepare_enterprises(args.registry, parcels)
    parcel_rows.to_csv(args.parcels_output, index=False)
    enterprise_rows.to_csv(args.enterprises_output, index=False)


if __name__ == "__main__":
    main()
