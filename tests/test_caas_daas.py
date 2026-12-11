#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only

End-to-end verification script for the iterated CaaS / DaaS services.

Prerequisite: the web API server must be running, e.g.
    python src/cloud/run/api_server.py

Usage:
    python tests/test_caas_daas.py [--base-url http://127.0.0.1:5000]
                                             [--skip-calc] [--only-dataset-checks]
"""

import argparse
import importlib.util
import os
import sys
import time

BASE_URL = "http://127.0.0.1:5000"

_here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                  "..", "src", "application")
if _here not in sys.path:
    sys.path.insert(0, _here)

RESULTS = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    RESULTS.append((status, name, detail))
    print(f"[{status}] {name}" + (f" - {detail}" if detail else ""))
    return condition


def load_sdk(base_url):
    """Load cemis.sdk via importlib and point it at the test server."""
    import config as app_config
    app_config.DATACENTER_REMOTE_HOST = base_url
    app_config.COMPUTING_REMOTE_HOST = base_url
    app_config.CHAINCODE_REMOTE_HOST = base_url

    spec = importlib.util.spec_from_file_location("cemis_sdk", os.path.join(_here, "cemis.sdk.py"))
    sdk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sdk)
    return sdk


def test_daas_datasets(sdk):
    daas = sdk.DaaS.Dataset()

    datasets = daas.list_datasets()
    check("DaaS list_datasets returns entries", len(datasets) >= 30, f"count={len(datasets)}")

    power = daas.list_datasets(sector='power')
    check("DaaS list_datasets sector filter", len(power) >= 2, f"power datasets={len(power)}")

    info = daas.get_dataset('power_fuels_beijing2021')
    check("DaaS get_dataset metadata", bool(info.get('path_or_table')), str(info.get('path_or_table')))

    records = daas.load_records('power_fuels_beijing2021', limit=5)
    check("DaaS load csv records", isinstance(records, list) and len(records) > 0,
          f"rows={len(records) if isinstance(records, list) else 'N/A'}")

    records = daas.load_records('roads_network_beijing2021', limit=3)
    check("DaaS load gpkg records", isinstance(records, list) and len(records) > 0,
          f"rows={len(records) if isinstance(records, list) else 'N/A'}")

    manifest = daas.load_records('grid_sample_inputs_beijing2021')
    check("DaaS load json dataset", isinstance(manifest, dict) and 'power' in manifest,
          f"keys={sorted(manifest.keys())[:5] if isinstance(manifest, dict) else type(manifest)}")

    raster = daas.load_records('grid_city_mask_beijing2021')
    check("DaaS load tif metadata", isinstance(raster, dict) and raster.get('width'),
          f"size={raster.get('width')}x{raster.get('height')}" if isinstance(raster, dict) else '')

    # register / delete round trip
    demo_name = 'e2e_demo_dataset'
    try:
        daas.delete_dataset(demo_name)
    except Exception:
        pass
    resp = daas.register_dataset(demo_name, 'data/beijing2020_demo/met_beijing_2020.csv',
                                 description='e2e demo', metadata={'sector': 'demo'})
    check("DaaS register_dataset", resp.get('status') == 'success', str(resp))
    resp = daas.delete_dataset(demo_name)
    check("DaaS delete_dataset", resp.get('status') == 'success', str(resp))

    # legacy vehicle/traffic/met endpoints via City
    city = sdk.DaaS.Dataset.City().load_data('beijing', 2020, sectors=['power'])
    check("DaaS City.load_data vehicle data", bool(city.vehicle.vpop),
          f"vpop rows={len(city.vehicle.vpop) if isinstance(city.vehicle.vpop, list) else 'dict'}")
    check("DaaS City.load_data traffic data", bool(city.traffic.speed), "")
    check("DaaS City.load_data met data", len(city.met.temperature) == 12,
          f"months={len(city.met.temperature)}")
    power_data = city.sector_data.get('power')
    check("DaaS City.load_data sector data", bool(power_data and power_data.datasets),
          f"power datasets={list(power_data.datasets.keys())[:3] if power_data else 'none'}")
    return daas, city


def test_caas_moves_and_chain(sdk):
    moves = sdk.CaaS.MOVES()
    city = sdk.DaaS.Dataset.City().load_data('beijing', 2020)

    ef = moves.calc(city.vehicle.vpop, city.vehicle.age, city.vehicle.vmt,
                    city.vehicle.road, city.vehicle.fuel, city.traffic.speed, city.met)
    check("CaaS MOVES.calc returns factors", isinstance(ef, dict) and len(ef) >= 7,
          f"factors={ef if isinstance(ef, dict) else ef}")

    contract = sdk.DaaS.Chain.contract
    tx_id = contract.pullTransaction("createEmission", ["beijing", 2020, {"CO2": 123.4}])
    contract.commitTransaction()
    tx = contract.queryTransaction(tx_id)
    check("Chain pull/commit/query", tx is not None and tx.get('status') == 'committed',
          str(tx.get('status')) if tx else "transaction not found")

    txs = contract.listTransactions("createEmission")
    check("Chain listTransactions", any(t['tx_id'] == tx_id for t in txs),
          f"createEmission count={len(txs)}")


def test_caas_sector_calcs(sdk, sectors, timeout=1800):
    calc = sdk.CaaS.Calc()
    supported = calc.sectors()
    check("CaaS calc sectors endpoint", set(sectors) <= set(supported.keys()),
          f"supported={sorted(supported.keys())}")

    for sector in sectors:
        start = time.time()
        try:
            task_id = calc.run(sector)
            task = calc.wait(task_id, timeout=timeout, poll=5)
            ok = task.get('status') == 'completed'
            results = task.get('result_paths') or []
            existing = [p for p in results if os.path.exists(p)]
            ok = ok and bool(existing)
            check(f"CaaS calc/{sector}", ok,
                  f"status={task.get('status')} exit={task.get('exit_code')} "
                  f"outputs={len(existing)}/{len(results)} {round(time.time() - start, 1)}s")
            if not ok and task.get('tail_log'):
                print("---- log tail ----")
                print(task['tail_log'])
        except Exception as e:
            check(f"CaaS calc/{sector}", False, f"exception: {e}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default=BASE_URL)
    parser.add_argument('--skip-calc', action='store_true',
                        help='Skip full sector calculations')
    parser.add_argument('--only-dataset-checks', action='store_true',
                        help='Only run DaaS dataset checks')
    args = parser.parse_args()

    sdk = load_sdk(args.base_url)

    print(f"== DaaS dataset checks against {args.base_url} ==")
    test_daas_datasets(sdk)

    print("== CaaS MOVES and chain checks ==")
    test_caas_moves_and_chain(sdk)

    if not args.only_dataset_checks and not args.skip_calc:
        # grid depends on the eight sector outputs; run it last
        sectors = ['power', 'aviation', 'heating', 'industrial_energy',
                   'industrial_process', 'buildings', 'agriculture', 'roads', 'grid']
        print("== CaaS full sector calculation jobs (this may take a while) ==")
        test_caas_sector_calcs(sdk, sectors)

    failed = [r for r in RESULTS if r[0] == 'FAIL']
    print("\n================ SUMMARY ================")
    for status, name, detail in RESULTS:
        print(f"{status:4s} {name}" + (f" | {detail}" if detail else ""))
    print(f"Total: {len(RESULTS)}, Passed: {len(RESULTS) - len(failed)}, Failed: {len(failed)}")
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
