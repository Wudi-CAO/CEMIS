"""Allocate the eight annual sector outputs to the Beijing study grid."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from rasterio.transform import rowcol


POINT_COLUMNS = {
    "power": ("longitude", "latitude", "co2_t"),
    "heating": ("Lon", "Lat", "tCO2"),
    "industrial_energy": ("longitude", "latitude", "tCO2"),
    "industrial_process": ("longitude", "latitude", "co2_t"),
}
VECTOR_TYPES = {"buildings": "area", "agriculture": "area", "roads": "length"}
SECTORS = (*POINT_COLUMNS, *VECTOR_TYPES, "aviation")
NODATA = -9999


def read_points(path, columns):
    lon, lat, emission = columns
    table = pd.read_csv(path, usecols=columns, float_precision="round_trip")
    return gpd.GeoDataFrame(
        {"tCO2": table[emission]}, geometry=gpd.points_from_xy(table[lon], table[lat]), crs=4326
    )


def read_aviation(path, runway_file):
    annual = pd.read_csv(path).query("Month == 'All_month'").set_index("Airport", verify_integrity=True)
    runways = pd.read_csv(runway_file, float_precision="round_trip")
    if set(runways.Airport) != set(annual.index):
        raise ValueError("Runways and annual aviation results must cover the same airports.")
    per_airport = runways.groupby("Airport").Airport.transform("size")
    lines = [
        shapely.LineString([(x_s, y_s), (x_e, y_e)])
        for x_s, y_s, x_e, y_e in runways[["x_s", "y_s", "x_e", "y_e"]].itertuples(index=False, name=None)
    ]
    return gpd.GeoDataFrame(
        {"tCO2": runways.Airport.map(annual["Total Emissions(t)"]) / per_airport},
        geometry=lines,
        crs=4326,
    )


def read_sector(sector, files):
    if sector in POINT_COLUMNS:
        return read_points(files[sector], POINT_COLUMNS[sector]), "point"
    if sector == "aviation":
        return read_aviation(files[sector], files["runways"]), "length"
    return gpd.read_file(files[sector], columns=["tCO2"]), VECTOR_TYPES[sector]


def line_overlap(parts, cells, layout, rows, cols):
    """Count line pieces exactly on a shared edge in the right or lower cell."""
    height, width = layout
    x0, y0, x1, y1 = shapely.bounds(cells).T
    east = shapely.linestrings(np.stack((np.column_stack((x1, y0)), np.column_stack((x1, y1))), axis=1))
    south = shapely.linestrings(np.stack((np.column_stack((x0, y0)), np.column_stack((x1, y0))), axis=1))
    length = shapely.length(parts)
    # The outermost east and south edges have no neighboring grid cell.
    for edge, shared in ((east, cols < width - 1), (south, rows < height - 1)):
        length[shared] -= shapely.length(shapely.intersection(parts[shared], edge[shared]))
    return np.maximum(length, 0)


def distribute(features, method, transform, crs, mask, cells, cell_tree):
    values = features.tCO2.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Annual tCO2 must be finite and nonnegative.")
    geom = features.geometry.to_crs(crs).to_numpy()[values > 0]
    amounts = values[values > 0]
    grid = np.zeros(mask.shape, dtype=np.float64)
    height, width = mask.shape
    repaired = 0
    if shapely.is_missing(geom).any() or shapely.is_empty(geom).any():
        raise ValueError("Positive emissions require nonempty geometries.")
    if method == "point":
        x, y = shapely.get_x(geom), shapely.get_y(geom)
        if not (np.isfinite(x).all() and np.isfinite(y).all()):
            raise ValueError("Point coordinates must be finite.")
        rows, cols = map(np.asarray, rowcol(transform, x, y))
        inside = (rows >= 0) & (rows < height) & (cols >= 0) & (cols < width)
        np.add.at(grid, (rows[inside], cols[inside]), amounts[inside])
        outside_extent = float(amounts[~inside].sum())
    else:
        types = ["Polygon", "MultiPolygon"] if method == "area" else ["LineString", "MultiLineString"]
        if not gpd.GeoSeries(geom).geom_type.isin(types).all():
            raise ValueError(f"{method} allocation expects geometries of type {types}.")
        invalid = ~shapely.is_valid(geom)
        repaired = int(invalid.sum())
        geom[invalid] = shapely.make_valid(geom[invalid])
        measure = shapely.area if method == "area" else shapely.length
        feature_size = measure(geom)
        if not np.isfinite(feature_size).all() or (feature_size <= 0).any():
            raise ValueError(f"Positive emissions require positive, finite {method}.")
        features_index, cell_index = cell_tree.query(geom, predicate="intersects")
        parts = shapely.intersection(geom[features_index], cells[cell_index])
        rows, cols = np.divmod(cell_index, width)
        overlap = measure(parts) if method == "area" else line_overlap(
            parts, cells[cell_index], mask.shape, rows, cols
        )
        coverage = np.bincount(features_index, weights=overlap, minlength=len(geom)) / feature_size
        extent = shapely.union(cells[0], cells[-1]).envelope
        expected = measure(shapely.intersection(geom, extent)) / feature_size
        np.testing.assert_allclose(coverage, expected, rtol=0, atol=1e-7)
        np.add.at(grid, (rows, cols), amounts[features_index] * overlap / feature_size[features_index])
        outside_extent = float(np.dot(amounts, np.maximum(1 - expected, 0)))

    outside_mask = float(grid[~mask].sum())
    grid[~mask] = 0
    inside_total = float(grid.sum())
    residual = float(values.sum()) - inside_total - outside_extent - outside_mask
    if not np.isclose(residual, 0, atol=0.001, rtol=0):
        raise ValueError(f"Unexplained grid allocation difference: {residual:.6f} t CO2.")
    return grid, {
        "records": len(values),
        "input_tCO2": float(values.sum()),
        "grid_tCO2": inside_total,
        "outside_extent_tCO2": outside_extent,
        "outside_mask_tCO2": outside_mask,
        "residual_tCO2": residual,
        "repaired_geometries": repaired,
    }


def write_raster(path, data, mask, profile):
    with rasterio.open(path, "w", **profile) as target:
        target.write(np.where(mask, data, NODATA), 1)
        target.set_band_unit(1, "t CO2 cell-1 yr-1")
        target.update_tags(year="2021", units="t CO2 cell-1 yr-1")


def run_grid(template, files, output_dir):
    required = set(SECTORS) | {"runways"}
    if files.keys() != required:
        raise ValueError(f"The input manifest must supply exactly {', '.join(sorted(required))}.")
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"Choose a new output directory: {output_dir}")
    with rasterio.open(template) as source:
        transform, crs = source.transform, source.crs
        pixel_axes = (transform.a, transform.b, transform.d, transform.e)
        if crs is None or crs.to_epsg() != 32650 or pixel_axes != (500, 0, 0, -500):
            raise ValueError("The template must be an EPSG:32650 grid of 500 m square cells.")
        city_mask = source.read(1)
        mask = city_mask == 1
        if not mask.any() or not np.isin(city_mask, [0, 1]).all():
            raise ValueError("The template must contain a binary city mask (0/1).")
        profile = dict(
            driver="GTiff", dtype="float64", count=1, nodata=NODATA, crs=crs,
            transform=transform, height=source.height, width=source.width,
            compress="deflate", predictor=3,
        )
    rows, cols = np.indices(mask.shape).reshape(2, -1)
    x, y = transform * (cols, rows)
    cells = shapely.box(x, y - 500, x + 500, y)
    cell_tree = shapely.STRtree(cells)
    total = np.zeros(mask.shape, dtype=np.float64)
    audit = dict(crs="EPSG:32650", transform=list(transform)[:6], shape=list(mask.shape),
                 valid_cells=int(mask.sum()), units="t CO2 cell-1 yr-1", sectors={})
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir.parent) as temp:
        staging = Path(temp) / "result"
        staging.mkdir()
        for sector in SECTORS:
            features, method = read_sector(sector, files)
            grid, audit["sectors"][sector] = distribute(features, method, transform, crs, mask, cells, cell_tree)
            total += grid
            write_raster(staging / f"{sector}_500m_2021.tif", grid, mask, profile)
        audit["total"] = {
            key: sum(sector[key] for sector in audit["sectors"].values())
            for key in ("input_tCO2", "grid_tCO2", "outside_extent_tCO2", "outside_mask_tCO2", "residual_tCO2")
        }
        np.testing.assert_allclose(total.sum(), audit["total"]["grid_tCO2"], rtol=0, atol=0.001)
        write_raster(staging / "total_500m_2021.tif", total, mask, profile)
        (staging / "grid_audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
        staging.rename(output_dir)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, required=True, help="Binary raster mask of the study grid")
    parser.add_argument("--inputs", type=Path, required=True, help="JSON paths relative to the manifest")
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for nine rasters and audit")
    args = parser.parse_args()
    manifest = json.loads(args.inputs.read_text(encoding="utf-8-sig"))
    inputs = {sector: args.inputs.parent / path for sector, path in manifest.items()}
    audit = run_grid(args.template, inputs, args.output_dir)
    print(f"Annual grid: {audit['total']['grid_tCO2']:,.3f} t CO2 | {audit['valid_cells']:,} valid cells")


if __name__ == "__main__":
    main()
