"""Reproduce the Beijing 2021 thermal power CO2 inventory."""

import argparse
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path


def read_csv(path, required_fields):
    with path.open(encoding="utf-8-sig", newline="") as source:
        table = csv.DictReader(source)
        if not set(required_fields).issubset(table.fieldnames or []):
            raise ValueError(f"{path} must contain {', '.join(required_fields)}")
        rows = list(table)
    if not rows or any(not (row[field] or "").strip() for row in rows for field in required_fields):
        raise ValueError(f"{path} must contain complete input rows")
    key = required_fields[0]
    if len({row[key].strip() for row in rows}) != len(rows):
        raise ValueError(f"{path} contains duplicate {key} entries")
    return rows


def nonnegative(value):
    number = Decimal(value)
    if not number.is_finite() or number < 0:
        raise ValueError(f"Expected a finite, nonnegative number, got {value!r}")
    return number


def calculate_fuel_co2_t(fuels):
    """Multiply each activity by its factor on the same fuel basis."""
    return sum(
        nonnegative(row["activity"]) * nonnegative(row["factor_10000_tco2_per_activity_unit"])
        for row in fuels
    ) * 10_000


def run_power_ghg_calc(fuel_file, plant_file, output_file):
    """Write one annual result row per plant and return the city's CO2 in tonnes."""
    fuel_file, plant_file, output_file = map(Path, (fuel_file, plant_file, output_file))
    if output_file.resolve() in {fuel_file.resolve(), plant_file.resolve()}:
        raise ValueError("The output path must differ from both input paths")

    fuels = read_csv(fuel_file, ("fuel", "activity", "factor_10000_tco2_per_activity_unit"))
    plant_fields = ("plant", "longitude", "latitude", "capacity_mw")
    plants = read_csv(plant_file, plant_fields)
    capacities = [nonnegative(plant["capacity_mw"]) for plant in plants]
    total_capacity = sum(capacities)
    if total_capacity <= 0:
        raise ValueError("Total installed capacity must be positive")

    total_co2_t = calculate_fuel_co2_t(fuels)
    with output_file.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=plant_fields + ("capacity_share", "co2_t"))
        writer.writeheader()
        for plant, capacity in zip(plants, capacities):
            share = capacity / total_capacity
            writer.writerow({
                **{field: plant[field] for field in plant_fields},
                "capacity_share": f"{share:.12f}",
                "co2_t": f"{total_co2_t * share:.6f}",
            })
    return total_co2_t


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fuels", type=Path, required=True, help="Fuel inputs and study-period factors CSV")
    parser.add_argument("--plants", type=Path, required=True, help="Thermal power plants CSV")
    parser.add_argument("--output", type=Path, required=True, help="Destination for the emissions CSV")
    args = parser.parse_args()
    try:
        total = run_power_ghg_calc(args.fuels, args.plants, args.output)
    except (OSError, ValueError, InvalidOperation) as exc:
        parser.error(str(exc))
    print(f"Total thermal power emissions: {total:,.2f} t CO2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
