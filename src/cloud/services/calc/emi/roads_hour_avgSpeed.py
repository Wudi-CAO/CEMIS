"""Prepare typical-day speeds from the original August 2021 road-speed files."""

import argparse
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

HOURS = [str(hour) for hour in range(24)]
WORKDAY_PARAMS = {
    "motorway": (88, [15, 15, 15], [8, 18, 13], [1, 1, 4]),
    "trunk": (74, [23, 23, 5], [8.5, 18.5, 12.5], [1, 1, 4]),
    "primary": (48, [7, 7, 3], [8, 18, 12], [1, 1, 4]),
    "secondary": (48, [7, 7, 3], [8.5, 17.5, 12], [1, 1, 4]),
    "tertiary": (39, [4, 4, 3], [8.5, 17.5, 12], [1, 1, 4]),
}
NON_WORKDAY_PARAMS = {
    "motorway": (89, [15, 15, 15], [9, 19, 13], [1, 1, 4]),
    "trunk": (75, [16, 16.8, 10], [8.5, 18.5, 13], [1, 1, 4]),
    "primary": (49, [5, 5, 3], [9, 18.5, 13], [1, 1, 4]),
    "secondary": (49, [5, 5, 3], [8.5, 18.5, 13], [1, 1, 4]),
    "tertiary": (40, [3, 3, 3], [8.5, 18, 12], [1, 1, 4]),
}


def generate_speed_templates(params):
    hours = np.arange(24)
    templates = {}
    for road_class, (baseline, drops, centres, widths) in params.items():
        curve = baseline * np.ones_like(hours, dtype=np.float32)
        for drop, centre, width in zip(drops, centres, widths):
            curve -= drop * np.exp(-((hours - centre) ** 2) / (2 * width ** 2))
        templates[road_class] = curve.round().astype(int)
    return templates


def run_calculate_road_avg_speed(speed_dir, road_info_file, output_dir):
    """Write both archived typical-day tables from the 31 source files."""
    speed_dir = Path(speed_dir)
    output_dir = Path(output_dir)
    roads = pd.read_csv(road_info_file, usecols=["fid", "fclass"])
    roads = roads.drop_duplicates("fid").sort_values("fid").reset_index(drop=True)
    if roads.empty or not np.array_equal(roads.fid, np.arange(1, len(roads) + 1)):
        raise ValueError("Road IDs must correspond to the source file data rows starting at 1.")
    if not roads.fclass.isin(WORKDAY_PARAMS).all():
        raise ValueError("The source road table contains an unsupported fclass.")

    parameters = {"weekday": WORKDAY_PARAMS, "weekend": NON_WORKDAY_PARAMS}
    totals = {day: np.zeros((len(roads), 24)) for day in parameters}
    counts = {day: np.zeros((len(roads), 24), dtype=np.int16) for day in parameters}
    for number in range(1, 32):
        day = date(2021, 8, number)
        day_type = "weekday" if day.weekday() < 5 else "weekend"
        path = speed_dir / f"{day}_hour_speed.txt"
        raw = pd.read_csv(path, header=0, names=HOURS, dtype=str, keep_default_na=False)
        if raw.shape != totals[day_type].shape:
            raise ValueError(f"{path} does not have the expected road count and 24 hours.")
        speed = raw.apply(pd.to_numeric, errors="coerce").to_numpy()
        valid = ~np.isnan(speed)
        np.add(totals[day_type], speed, out=totals[day_type], where=valid)
        counts[day_type] += valid

    output_dir.mkdir(parents=True, exist_ok=True)
    for day_type, params in parameters.items():
        observed = counts[day_type] != 0
        mean = np.zeros_like(totals[day_type])
        np.divide(totals[day_type], counts[day_type], out=mean, where=observed)
        mean = np.rint(mean)
        for road_class, curve in generate_speed_templates(params).items():
            rows = roads.fclass.eq(road_class).to_numpy()
            mean[rows] = np.where(observed[rows], mean[rows], curve)
        table = roads.join(pd.DataFrame(mean, columns=HOURS))
        table.to_csv(output_dir / f"{day_type}_avgSpeed.csv", index=False, float_format="%.0f")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed-dir", type=Path, required=True)
    parser.add_argument("--road-info", type=Path, required=True, help="ROE post_map.csv")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    run_calculate_road_avg_speed(args.speed_dir, args.road_info, args.output_dir)


if __name__ == "__main__":
    main()

