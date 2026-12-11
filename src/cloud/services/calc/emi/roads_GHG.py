"""Reproduce the Beijing 2021 road CO₂ calculation from typical-day speeds."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString

from .roads_hour_avgFlow import calculate_hourly_road_flow, LANE_CONFIG, DEFAULT_SPEEDS
from .roads_hour_sourceTypeEF import speed_bins

HOURS = [str(hour) for hour in range(24)]
VEHICLES = ("11MC", "21LB", "32LT", "41MB", "42HB", "52MT", "62HT")
DAYS = {"weekday": (5, 250), "weekend": (2, 115)}
SPEED_EDGES = [lower for lower, upper in speed_bins if lower < upper]


def read_roads(path):
    """Read a prepared road layer or the archived endpoint and length table."""
    path = Path(path)
    if path.suffix.lower() == ".csv":
        columns = ["fid", "fclass", "road_len", "x_s", "y_s", "x_e", "y_e"]
        table = pd.read_csv(path, usecols=columns, float_precision="round_trip")
        table = table.drop_duplicates("fid")
        lines = [
            LineString([(start_x, start_y), (end_x, end_y)])
            for start_x, start_y, end_x, end_y in table[columns[3:]].itertuples(index=False, name=None)
        ]
        roads = gpd.GeoDataFrame(table[columns[:3]], geometry=lines, crs="EPSG:4326")
    else:
        roads = gpd.read_file(path)

    roads = roads.set_index("fid", verify_integrity=True).sort_index()
    if roads.empty or roads.index.hasnans:
        raise ValueError("The road layer must contain nonempty, unique fid values.")
    if not roads.fclass.isin(LANE_CONFIG).all():
        raise ValueError("The road layer contains an unsupported fclass.")
    lengths = pd.to_numeric(roads.road_len, errors="raise")
    if not np.isfinite(lengths).all() or (lengths < 0).any():
        raise ValueError("road_len must contain finite nonnegative lengths in metres.")
    if roads.crs is None or not roads.geometry.geom_type.isin(["LineString", "MultiLineString"]).all():
        raise ValueError("The road layer requires line geometries and a defined CRS.")
    roads["road_len"] = lengths
    return roads[["fclass", "road_len", roads.geometry.name]]


def read_speeds(path, roads):
    table = pd.read_csv(path, usecols=["fid", "fclass", *HOURS])
    table = table.set_index("fid", verify_integrity=True).sort_index()
    if not table.index.equals(roads.index) or not table.fclass.equals(roads.fclass):
        raise ValueError(f"Road IDs and classes in {path} must match the road layer.")
    speeds = table[HOURS].to_numpy(dtype=float)
    if np.isinf(speeds).any() or np.any(speeds < 0):
        raise ValueError(f"{path} contains an invalid speed.")
    defaults = roads.fclass.map(DEFAULT_SPEEDS).to_numpy()[:, None]
    return np.where(np.isnan(speeds), defaults, speeds)


def read_vehicle_shares(path, classes):
    shares = pd.read_csv(path)
    shares = shares.set_index(["dayID", "sourceType", "fclass"], verify_integrity=True)
    required = pd.MultiIndex.from_product(
        ([day_id for day_id, _ in DAYS.values()], VEHICLES, pd.unique(classes)),
        names=shares.index.names,
    )
    if not required.isin(shares.index).all():
        raise ValueError("The vehicle share table is missing a day, vehicle, or road class.")
    # Blanks in the archived share table are treated as zero.
    hour_shares = shares.loc[required, HOURS].replace(r"^\s*$", np.nan, regex=True)
    hour_shares = hour_shares.apply(pd.to_numeric, errors="raise").fillna(0)
    if not ((hour_shares >= 0) & (hour_shares <= 100)).all().all():
        raise ValueError("Vehicle shares must be percentages from 0 to 100.")
    return hour_shares.sort_index()


def read_factors(path):
    table = pd.read_csv(path).set_index("avgSpeedBinID", verify_integrity=True).sort_index()
    if not table.index.equals(pd.Index(range(len(speed_bins)))):
        raise ValueError("The CO₂ factor table must contain all 17 speed bins.")
    factors = table.loc[:, list(VEHICLES)].astype(float)
    if not np.isfinite(factors).all().all() or (factors < 0).any().any():
        raise ValueError("CO₂ factors must contain finite nonnegative rates.")
    return factors


def calculate_vehicle_flow(road_flow, share_percent):
    hourly = np.round(road_flow * share_percent / 100)
    return np.column_stack([hourly, hourly.mean(axis=1).round()])


def calculate_vehicle_factors(speeds_by_bin, factors):
    hourly = factors[speeds_by_bin]
    # The archived reduction adds the 24 hourly values in column order.
    daily_mean = np.asfortranarray(hourly).mean(axis=1).round(5)
    return np.column_stack([hourly, daily_mean])


def calculate_day_emissions(speeds, classes, lengths_m, shares, factors, day_id):
    """Return hourly kg CO₂ and the separate archived avg column."""
    road_flow = calculate_hourly_road_flow(speeds, classes)
    bins = np.searchsorted(SPEED_EDGES, speeds, side="right")
    intensity = np.zeros((len(classes), 25), dtype=float)
    for vehicle in VEHICLES:
        percentages = shares.loc[(day_id, vehicle)].reindex(classes).to_numpy()
        vehicle_flow = calculate_vehicle_flow(road_flow, percentages)
        vehicle_factors = calculate_vehicle_factors(bins, factors[vehicle].to_numpy())
        intensity += (vehicle_flow * vehicle_factors).round(3)
    return (intensity.round(3) * lengths_m[:, None] * 0.001).round(3)


def run_road_case(input_dir, output_file, roads_file=None):
    """Run the archived calculation and atomically write one spatial result."""
    input_dir = Path(input_dir)
    output_file = Path(output_file)
    if not output_file.name or output_file.suffix.lower() != ".gpkg":
        raise ValueError("The road output must be a GeoPackage (.gpkg).")
    roads_path = Path(roads_file) if roads_file else input_dir / "roads_sample.gpkg"
    if output_file.resolve() == roads_path.resolve():
        raise ValueError("Choose an output path different from the road input.")
    roads = read_roads(roads_path)
    classes = roads.fclass.to_numpy()
    shares = read_vehicle_shares(input_dir / "sourceTypeFraction_road_hour.csv", classes)
    factors = read_factors(input_dir / "co2_factors.csv")
    lengths = roads.road_len.to_numpy()
    hourly = {}
    annual = np.zeros(len(roads), dtype=float)
    for day, (day_id, number_of_days) in DAYS.items():
        speeds = read_speeds(input_dir / f"{day}_avgSpeed.csv", roads)
        emissions = calculate_day_emissions(speeds, classes, lengths, shares, factors, day_id)
        hourly.update({f"{day}_{hour:02d}_kgCO2": emissions[:, hour] for hour in range(24)})
        # The archived annual calculation uses avg factor × avg flow by vehicle.
        annual += emissions[:, -1] * 24 * number_of_days * 0.001
    values = pd.DataFrame({"tCO2": annual, **hourly}, index=roads.index)
    result = roads[["fclass", roads.geometry.name]].join(values).reset_index()

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_file.parent) as temp:
        temporary_output = Path(temp) / output_file.name
        result.to_file(temporary_output, layer="road_emissions", driver="GPKG", index=False, FID="gpkg_fid")
        temporary_output.replace(output_file)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--roads", type=Path, help="Override the prepared roads_sample.gpkg layer.")
    parser.add_argument("--output", type=Path, required=True, help="Output GeoPackage.")
    args = parser.parse_args()
    result = run_road_case(args.input_dir, args.output, roads_file=args.roads)
    print(f"{len(result):,} road segments | {result.tCO2.sum():,.4f} t CO2")


if __name__ == "__main__":
    main()

