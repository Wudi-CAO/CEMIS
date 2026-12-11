#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import argparse
import json
from decimal import InvalidOperation
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from .power_GHG import calculate_fuel_co2_t, nonnegative, read_csv


# Buildings with mixed uses participate in both corresponding allocations.
CLASSIFICATION = {
    "住宅": "Residential",
    "商业": "Commercial",
    "公共": "Public",
    "商住混合": "Mixed Commercial-Residential",
    "住公混合": "Mixed Public-Residential",
    "商公混合": "Mixed Commercial-Public",
    "其他": "Other",
    "未分类": "Unclassified",
}
ALLOCATIONS = {
    "residential": (("Residential", "Mixed Commercial-Residential", "Mixed Public-Residential"), "all_area"),
    "commercial": (("Commercial", "Mixed Commercial-Residential", "Mixed Commercial-Public"), "floor_area"),
    "public": (("Public", "Mixed Public-Residential", "Mixed Commercial-Public"), "floor_area"),
}
PROXIES = ["floor_area", "all_area", "DN", "Pop"]


def calculate_building_totals_t(fuel_file):
    """Calculate the three annual direct-emissions totals in tonnes of CO2."""
    fields = ("yearbook_cell", "category", "fuel", "activity", "retained_share", "factor_10000_tco2_per_activity_unit")
    fuels = read_csv(Path(fuel_file), fields)
    groups = {category: [] for category in ALLOCATIONS}
    fuel_keys = set()
    for row in fuels:
        category = row["category"]
        key = (category, row["fuel"])
        if category not in groups or key in fuel_keys:
            raise ValueError(f"Unexpected or duplicate category and fuel: {key}")
        fuel_keys.add(key)
        share = nonnegative(row["retained_share"])
        if share > 1:
            raise ValueError(f"Retained share exceeds 1 for {key}")
        groups[category].append({**row, "activity": nonnegative(row["activity"]) * share})
    if not all(groups.values()):
        raise ValueError("Fuel inputs must cover residential, commercial, and public buildings")
    return {category: calculate_fuel_co2_t(rows) for category, rows in groups.items()}


def building_proxy_inputs(buildings):
    required = set(PROXIES + ["bld_type"])
    if not required.issubset(buildings.columns):
        raise ValueError(f"Missing building fields: {', '.join(sorted(required - set(buildings.columns)))}")
    if buildings.empty:
        raise ValueError("Building input is empty")

    types = buildings["bld_type"].replace(CLASSIFICATION)
    if not types.dropna().isin(CLASSIFICATION.values()).all():
        raise ValueError("Building input contains an unrecognized building type")
    proxies = buildings[PROXIES].apply(pd.to_numeric).fillna(0)
    if not np.isfinite(proxies.to_numpy()).all():
        raise ValueError("Building proxies must be finite")
    return types, proxies


def category_proxies(proxies, selected, area_field):
    features = proxies.loc[selected]
    adjusted_area = features[area_field].mask(features["floor_area"] > 10_000, 1_000)
    return features[["DN", "Pop"]].assign(area=adjusted_area)


def proxy_ranges(features):
    return {name: [float(values.min()), float(values.max())] for name, values in features.items()}


def normalize_column(series, bounds, count):
    lower, upper = bounds
    if not np.isfinite(bounds).all() or lower > upper:
        raise ValueError(f"Invalid citywide normalization range for {series.name}")
    if not series.between(lower, upper).all():
        raise ValueError(f"{series.name} is outside its citywide normalization range")
    if lower == upper:
        return pd.Series(1 / count, index=series.index)
    return (series - lower) / (upper - lower)


def building_weights(features, ranges, count):
    area = normalize_column(features["area"], ranges["area"], count)
    light = normalize_column(features["DN"], ranges["DN"], count)
    population = normalize_column(features["Pop"], ranges["Pop"], count)
    return area + light + population


def calculate_building_normalization(buildings):
    """Calculate v3 normalization parameters from the full Beijing inputs."""
    types, proxies = building_proxy_inputs(buildings)
    parameters = {}
    for category, (eligible_types, area_field) in ALLOCATIONS.items():
        features = category_proxies(proxies, types.isin(eligible_types), area_field)
        count = len(features)
        if count == 0:
            raise ValueError(f"No buildings eligible for the {category} total")
        ranges = proxy_ranges(features)
        parameters[category] = {
            "eligible_count": count,
            "proxy_min_max": ranges,
            "weight_sum": float(building_weights(features, ranges, count).sum()),
        }
    return parameters


def allocate_buildings_t(buildings, totals_t, normalization=None):
    """Use v3 weights, based on a full input or matching citywide parameters."""
    types, proxies = building_proxy_inputs(buildings)
    if normalization is not None and (not isinstance(normalization, dict) or normalization.keys() != ALLOCATIONS.keys()):
        raise ValueError("Normalization parameters must cover all three building categories")
    result = buildings.copy()
    result["tCO2"] = 0.0
    for category, (eligible_types, area_field) in ALLOCATIONS.items():
        total_t = float(nonnegative(str(totals_t[category])))
        eligible = types.isin(eligible_types)
        if total_t == 0:
            continue
        if not eligible.any():
            if normalization is not None:
                continue
            raise ValueError(f"No buildings eligible for the {category} total")
        features = category_proxies(proxies, eligible, area_field)
        if normalization is None:
            weight = building_weights(features, proxy_ranges(features), len(features))
            weight_sum = weight.sum()
        else:
            parameters = normalization[category]
            count = parameters["eligible_count"]
            if type(count) is not int or count < len(features):
                raise ValueError(f"Invalid citywide building count for {category}")
            weight = building_weights(features, parameters["proxy_min_max"], count)
            weight_sum = parameters["weight_sum"]
            if not np.isfinite(weight_sum) or weight_sum <= 0 or weight.sum() > weight_sum + 1e-10:
                raise ValueError(f"Invalid citywide weight sum for {category}")
        result.loc[eligible, "tCO2"] += (weight / weight_sum) * total_t

    result["tCO2"] = result["tCO2"].round(5)
    return result


def write_building_emissions(input_file, output_file, totals_t, normalization=None):
    input_file, output_file = Path(input_file), Path(output_file)
    if input_file.resolve() == output_file.resolve():
        raise ValueError("Building input and output paths must differ")
    is_csv = input_file.suffix.lower() == ".csv"
    if is_csv != (output_file.suffix.lower() == ".csv"):
        raise ValueError("Use two CSV paths or two vector paths")
    if is_csv:
        buildings = pd.read_csv(input_file, dtype={"building_id": "string"}, float_precision="round_trip")
    else:
        buildings = gpd.read_file(input_file)
    if is_csv or normalization is not None:
        if "building_id" not in buildings:
            raise ValueError("The proxy input must contain building_id")
        ids = buildings["building_id"].astype("string").str.strip().fillna("")
        if ids.eq("").any() or ids.duplicated().any():
            raise ValueError("Building identifiers must be nonempty and unique")
    result = allocate_buildings_t(buildings, totals_t, normalization)
    if is_csv:
        result[["building_id", "tCO2"]].to_csv(output_file, index=False)
    else:
        if normalization is not None:
            result = result[["building_id", "tCO2", result.geometry.name]]
        result.to_file(output_file, index=False)
    return len(result)


def run_buildings_case(fuel_file, input_file, output_file, normalization_file=None):
    references = [Path(fuel_file).resolve()]
    if normalization_file is not None:
        references.append(Path(normalization_file).resolve())
    if Path(output_file).resolve() in references:
        raise ValueError("Emission output path must differ from all input paths")
    totals_t = calculate_building_totals_t(fuel_file)
    normalization = None
    if normalization_file is not None:
        with Path(normalization_file).open(encoding="utf-8-sig") as source:
            normalization = json.load(source)
        if normalization is None:
            raise ValueError("Missing citywide normalization parameters")
    count = write_building_emissions(input_file, output_file, totals_t, normalization)
    return totals_t, count


def run_buildings_ghg_calc(
    input_path, output_path, emission_residential=None, emission_commercial=None, emission_public=None
):
    """Allocate explicit service totals supplied in units of 10,000 tonnes of CO2."""
    legacy = (emission_residential, emission_commercial, emission_public)
    if any(value is None for value in legacy):
        raise ValueError("Supply all three annual totals or use the fuel table entry point")
    totals_t = {category: nonnegative(str(value)) * 10_000 for category, value in zip(ALLOCATIONS, legacy)}
    write_building_emissions(input_path, output_path, totals_t)
    return True


def main():
    parser = argparse.ArgumentParser(description="Calculate Beijing 2021 building emissions")
    parser.add_argument("--fuels", type=Path, required=True, help="Fuel activity, retained share, and factor CSV")
    parser.add_argument("--buildings", type=Path, help="Prepared building attributes or footprints")
    parser.add_argument("--normalization", type=Path, help="Citywide proxy parameters for a subset")
    parser.add_argument("--output", type=Path, help="Destination vector or CSV for the v3 allocation")
    args = parser.parse_args()
    if (args.buildings is None) != (args.output is None):
        parser.error("--buildings and --output must be supplied together")
    if args.normalization is not None and args.buildings is None:
        parser.error("--normalization requires --buildings and --output")
    try:
        if args.buildings is None:
            totals_t = calculate_building_totals_t(args.fuels)
        else:
            totals_t, count = run_buildings_case(args.fuels, args.buildings, args.output, args.normalization)
            print(f"Allocated emissions across {count:,} building records")
    except (OSError, ValueError, InvalidOperation, KeyError, TypeError) as exc:
        parser.error(str(exc))
    for category, total_t in totals_t.items():
        print(f"{category.capitalize()}: {total_t:,.3f} t CO2")
    print(f"Total: {sum(totals_t.values()):,.3f} t CO2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
