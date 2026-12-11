"""Prepare heating parcel attributes using the study-period zonal statistics."""

import argparse
from pathlib import Path

import geopandas as gpd
import rasterio
from rasterstats import zonal_stats

HEATING_LAND_USE = {"101", "301", "402", "501", "502", "503"}
ZONAL_CRS = "ESRI:102025"


def prepare_heating_proxies(land_use, nightlight, population, output):
    """Take the Beijing EULUC extract and the prepared Beijing rasters as inputs."""
    parcels = gpd.read_file(land_use)
    selected = parcels["Level2"].astype(str).isin(HEATING_LAND_USE)
    parcels = parcels.loc[selected].reset_index(drop=True)
    if parcels.empty:
        raise ValueError("No parcels with the study's heating land-use classes")
    parcels["parcel_row"] = parcels.index
    if "F_AREA" not in parcels:
        parcels["F_AREA"] = parcels.to_crs(32650).area
    albers = parcels.to_crs(ZONAL_CRS)
    for field, raster in (("DN", nightlight), ("Pop", population)):
        with rasterio.open(raster) as source:
            if source.crs != rasterio.crs.CRS.from_string(ZONAL_CRS):
                raise ValueError(f"{raster} must be prepared in {ZONAL_CRS} before zonal statistics")
            # Load the Beijing extract once and reuse its native pixel grid.
            transform = source.transform
            pixels = source.read(1)
        statistics = zonal_stats(
            albers.geometry, pixels, affine=transform, stats=["sum"], nodata=-9999, all_touched=True,
        )
        parcels[field] = [item["sum"] if item["sum"] is not None else 0.0 for item in statistics]
    fields = ["parcel_row", "F_AREA", "DN", "Pop", parcels.geometry.name]
    parcels[fields].to_file(output, layer="heating_parcels", driver="GPKG", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--land-use", type=Path, required=True, help="Beijing EULUC extract with Level2")
    parser.add_argument("--nightlight", type=Path, required=True, help="Beijing 2021 VIIRS average in ESRI:102025")
    parser.add_argument("--population", type=Path, required=True, help="Beijing 2020 WorldPop counts in ESRI:102025")
    parser.add_argument("--output", type=Path, required=True, help="Destination GeoPackage")
    args = parser.parse_args()
    if args.output.resolve() in {p.resolve() for p in (args.land_use, args.nightlight, args.population)}:
        parser.error("The output path must differ from all input paths")
    prepare_heating_proxies(args.land_use, args.nightlight, args.population, args.output)


if __name__ == "__main__":
    main()
