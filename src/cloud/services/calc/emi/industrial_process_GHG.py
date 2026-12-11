"""Calculate annual industrial process CO2 and allocate it to facility points."""

import argparse
import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .power_GHG import nonnegative, read_csv


def run_industrial_process(activity_file, site_file, output_file):
    activity_file, site_file, output_file = map(Path, (activity_file, site_file, output_file))
    if output_file.resolve() in {activity_file.resolve(), site_file.resolve()}:
        raise ValueError("The output path must differ from both input paths")

    product_fields = ("product", "activity_t", "factor_tco2_per_t")
    products = read_csv(activity_file, product_fields)
    product_totals = {
        row["product"].strip(): nonnegative(row["activity_t"]) * nonnegative(row["factor_tco2_per_t"])
        for row in products
    }

    site_fields = ("site_id", "product", "longitude", "latitude", "allocation_weight")
    sites = read_csv(site_file, site_fields)
    weights = [nonnegative(site["allocation_weight"]) for site in sites]
    product_weights = defaultdict(Decimal)
    for site, weight in zip(sites, weights):
        product_weights[site["product"].strip()] += weight
    if product_weights.keys() != product_totals.keys():
        raise ValueError("The activity and site tables must cover the same products")
    if any(weight <= 0 for weight in product_weights.values()):
        raise ValueError("Each product must have a positive sum of site weights")

    with output_file.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=site_fields + ("allocation_share", "co2_t"))
        writer.writeheader()
        for site, weight in zip(sites, weights):
            product = site["product"].strip()
            share = weight / product_weights[product]
            writer.writerow({
                **{field: site[field].strip() for field in site_fields},
                "allocation_share": f"{share:.12f}",
                "co2_t": f"{product_totals[product] * share:.6f}",
            })
    return sum(product_totals.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activities", type=Path, required=True, help="Product activity and emission intensity CSV")
    parser.add_argument("--sites", type=Path, required=True, help="Facility point and allocation weight CSV")
    parser.add_argument("--output", type=Path, required=True, help="Destination for the emissions CSV")
    args = parser.parse_args()
    try:
        total = run_industrial_process(args.activities, args.sites, args.output)
    except (OSError, ValueError, InvalidOperation) as exc:
        parser.error(str(exc))
    print(f"Annual industrial process emissions: {total:,.2f} t CO2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
