"""Reproduce annual industrial energy CO2 emissions from prepared inputs."""

import argparse
from decimal import InvalidOperation
from pathlib import Path

import numpy as np
import pandas as pd

from .heating_GHG import normalize_column
from .power_GHG import calculate_fuel_co2_t, nonnegative, read_csv


def calculate_industrial_energy_total_t(fuel_file):
    fields = (
        "fuel", "industry", "non_energy", "construction",
        "factor_10000_tco2_per_activity_unit",
    )
    fuels = read_csv(Path(fuel_file), fields)
    for fuel in fuels:
        industry = nonnegative(fuel["industry"])
        non_energy = nonnegative(fuel["non_energy"])
        if non_energy > industry:
            raise ValueError(f"Non-energy use exceeds industrial consumption for {fuel['fuel']}")
        fuel["activity"] = industry - non_energy + nonnegative(fuel["construction"])
    return calculate_fuel_co2_t(fuels)


def allocate_industrial_energy_t(parcels, enterprises, annual_total):
    """Allocate the city total to parcels and their matched enterprises or centroids."""
    parcel_fields = ["land_id", "longitude", "latitude", "area", "nightlight"]
    enterprise_fields = ["land_id", "longitude", "latitude", "capital_share"]
    parcels = parcels[parcel_fields].set_index("land_id", verify_integrity=True)
    points = enterprises[enterprise_fields].copy()
    if parcels.empty or not np.isfinite(parcels.to_numpy(dtype=float)).all():
        raise ValueError("Expected nonempty parcels with finite attributes")
    if (parcels["area"] <= 0).any() or (parcels["nightlight"] < 0).any():
        raise ValueError("Parcel areas must be positive and nightlight must be nonnegative")
    if not np.isfinite(points.to_numpy(dtype=float)).all() or (points.capital_share < 0).any():
        raise ValueError("Enterprise locations and shares must be finite with nonnegative shares")
    if not points.land_id.isin(parcels.index).all():
        raise ValueError("All matched enterprises must reference a parcel in the input")
    if not np.allclose(points.groupby("land_id").capital_share.sum(), 1, rtol=0, atol=1e-12):
        raise ValueError("Enterprise shares must sum to one in every matched parcel")

    weight = normalize_column(parcels["area"]) + normalize_column(parcels["nightlight"])
    parcel_emissions = weight / weight.sum() * float(annual_total)

    points["source_type"] = "enterprise"
    proxies = parcels.loc[~parcels.index.isin(points.land_id), ["longitude", "latitude"]].reset_index()
    proxies["capital_share"] = 1.0
    proxies["source_type"] = "parcel_centroid"
    if not proxies.empty:
        points = pd.concat([points, proxies], ignore_index=True)
    points.insert(0, "point_id", [f"IE_{i}" for i in range(1, len(points) + 1)])
    points["tCO2"] = points.land_id.map(parcel_emissions) * points.capital_share
    return points


def run_industrial_energy(fuel_file, parcel_file, enterprise_file, output_file):
    fuel_file, parcel_file, enterprise_file, output_file = map(
        Path, (fuel_file, parcel_file, enterprise_file, output_file),
    )
    if output_file.resolve() in {p.resolve() for p in (fuel_file, parcel_file, enterprise_file)}:
        raise ValueError("The output path must differ from all input paths")
    annual_total = calculate_industrial_energy_total_t(fuel_file)
    parcels = pd.read_csv(parcel_file, float_precision="round_trip")
    enterprises = pd.read_csv(enterprise_file, float_precision="round_trip")
    points = allocate_industrial_energy_t(parcels, enterprises, annual_total)
    points.to_csv(output_file, index=False)
    return annual_total, len(points)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fuels", type=Path, required=True)
    parser.add_argument("--parcels", type=Path, required=True)
    parser.add_argument("--enterprises", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        total, count = run_industrial_energy(args.fuels, args.parcels, args.enterprises, args.output)
    except (OSError, ValueError, InvalidOperation, KeyError) as exc:
        parser.error(str(exc))
    print(f"Annual industrial energy emissions: {total:,.2f} t CO2 across {count:,} points")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
