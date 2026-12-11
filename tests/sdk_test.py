#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only

Regression for ``src/application/cemis.sdk.py`` against a running stack.

Every wrapped endpoint is called through the SDK only, so a drifted response
shape shows up here instead of in a user's notebook. The peer URL is used for the
checks that need proof that state is shared between API processes.

Prerequisite:
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_stack.ps1 -ApiPorts 5000,5001 -WorkerIds wA,wB

Usage:
    python tests/sdk_test.py [--base-url http://127.0.0.1:5000]
                       [--peer-url http://127.0.0.1:5001] [--skip-calc]
"""

import argparse
import importlib.util
import os
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, '..', 'src', 'application'))
if APP not in sys.path:
    sys.path.insert(0, APP)

RESULTS = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    RESULTS.append((status, name, detail))
    print(f"[{status}] {name}" + (f" - {detail}" if detail else ""))
    return condition


def load_sdk(base_url):
    """Load cemis.sdk via importlib and point it at one API process."""
    import config as app_config
    app_config.DATACENTER_REMOTE_HOST = base_url
    app_config.COMPUTING_REMOTE_HOST = base_url
    app_config.CHAINCODE_REMOTE_HOST = base_url

    spec = importlib.util.spec_from_file_location("cemis_sdk_" + str(len(RESULTS)),
                                                 os.path.join(APP, "cemis.sdk.py"))
    sdk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sdk)
    return sdk


# -----------------------------------------------------------------------------
# transport

def test_transport(sdk):
    client = sdk.CloudClient(remote_host="http://127.0.0.1:5000")
    check("CloudClient exposes the four verbs",
          all(callable(getattr(client, m, None)) for m in ('get', 'post', 'put', 'delete')))

    try:
        sdk.cloud.get("/api/datacenter/datasets/definitely_not_a_dataset")
        check("CloudAPIError carries the status code", False, "no exception raised")
        return
    except sdk.CloudAPIError as e:
        check("CloudAPIError carries the status code",
              e.is_not_found() and e.status_code == 404, f"status={e.status_code}")


# -----------------------------------------------------------------------------
# DaaS dataset catalog

def test_datasets(sdk):
    daas = sdk.DaaS.Dataset()

    everything = daas.list_datasets()
    check("Dataset.list_datasets", len(everything) >= 30, f"count={len(everything)}")

    page = daas.list_datasets_page(limit=5)
    check("Dataset.list_datasets_page reports total",
          len(page.get('datasets', [])) == 5 and page.get('total') == len(everything),
          f"count={len(page.get('datasets', []))} total={page.get('total')}")

    walked = daas.iter_datasets(page=7)
    check("Dataset.iter_datasets walks every page", len(walked) == len(everything),
          f"walked={len(walked)} total={len(everything)}")

    csv_only = daas.list_datasets(fmt='csv')
    check("Dataset.list_datasets format filter",
          csv_only and all((d.get('metadata') or {}).get('format') == 'csv' for d in csv_only),
          f"csv datasets={len(csv_only)}")

    power = daas.list_datasets(sector='power')
    check("Dataset.list_datasets sector filter", len(power) >= 2, f"power={len(power)}")

    found = daas.list_datasets(q='fuel')
    check("Dataset.list_datasets text filter",
          found and all('fuel' in (d.get('name', '') + ' ' + (d.get('description') or '')).lower()
                        for d in found),
          f"matched={len(found)}")

    stats = daas.stats()
    check("Dataset.stats", stats.get('total') == len(everything)
          and stats.get('sectors') and stats.get('formats'),
          f"total={stats.get('total')} sectors={len(stats.get('sectors') or {})}")

    seeded = daas.seed()
    check("Dataset.seed is idempotent",
          seeded.get('status') == 'success' and seeded.get('total') >= len(everything),
          f"seeded={seeded.get('seeded')} total={seeded.get('total')}")

    preview = daas.preview('power_fuels_beijing2021', rows=3)
    check("Dataset.preview", preview.get('kind') == 'records'
          and len(preview.get('rows') or []) <= 3 and preview.get('columns'),
          f"columns={preview.get('columns')}")

    records = daas.load_records('power_fuels_beijing2021', limit=4)
    check("Dataset.load_records", isinstance(records, list) and len(records) > 0,
          f"rows={len(records) if isinstance(records, list) else 'N/A'}")

    return daas


def test_dataset_writes(sdk, daas):
    name = 'sdk_probe_dataset'
    try:
        daas.delete_dataset(name)
    except sdk.CloudAPIError:
        pass

    registered = daas.register_dataset(name, 'data/beijing2021_power/fuels.csv',
                                       description='sdk probe', data_type='file',
                                       metadata={'sector': 'probe', 'tag': 'first'})
    check("Dataset.register_dataset", registered.get('status') == 'success',
          str(registered.get('message')))

    updated = daas.update_dataset(name, description='sdk probe updated',
                                 metadata={'extra': 'kept'})
    metadata = (updated.get('dataset') or {}).get('metadata') or {}
    check("Dataset.update_dataset merges metadata",
          updated.get('status') == 'success'
          and (updated.get('dataset') or {}).get('description') == 'sdk probe updated'
          and metadata.get('sector') == 'probe' and metadata.get('extra') == 'kept',
          f"metadata={sorted(metadata)}")

    replaced = daas.update_dataset(name, metadata={'only': 'this'}, merge_metadata=False)
    check("Dataset.update_dataset can replace metadata",
          (replaced.get('dataset') or {}).get('metadata') == {'only': 'this'},
          str((replaced.get('dataset') or {}).get('metadata')))

    removed = daas.delete_dataset(name)
    check("Dataset.delete_dataset", removed.get('status') == 'success', str(removed.get('message')))

    check("Dataset.get_dataset after delete is a 404",
          _raises_not_found(sdk, lambda: daas.get_dataset(name)))

    check("Dataset.delete_dataset of an unknown name is a 404",
          _raises_not_found(sdk, lambda: daas.delete_dataset(name)))


def _raises_not_found(sdk, callable_):
    """True only when the call fails with a 404 answer, not with any error."""
    try:
        callable_()
        return False
    except sdk.CloudAPIError as e:
        return e.is_not_found()
    except Exception:
        return False


# -----------------------------------------------------------------------------
# ledger

def test_chain(sdk, peer):
    contract = sdk.DaaS.Chain.contract
    peer_contract = peer.DaaS.Chain.contract
    suffix = uuid.uuid4().hex[:8]

    created = contract.createTransaction('sdkProbe', ['beijing', 2021, {'CO2': 1.5}],
                                        idempotency_key='sdk-idem-' + suffix)
    tx_id = created.get('tx_id')
    check("Chain.createTransaction records a pending transaction",
          bool(tx_id) and created.get('transaction', {}).get('status') == 'pending',
          f"tx_id={tx_id}")

    again = contract.createTransaction('sdkProbe', ['beijing', 2021, {'CO2': 1.5}],
                                      idempotency_key='sdk-idem-' + suffix)
    check("Chain.createTransaction honours the idempotency key",
          again.get('tx_id') == tx_id, f"second tx_id={again.get('tx_id')}")

    pending_ids = [tx.get('tx_id') for tx in contract.listPending()]
    check("Chain.listPending", tx_id in pending_ids, f"pending={len(pending_ids)}")

    committed = contract.submitTransaction(tx_id)
    check("Chain.submitTransaction assigns a block",
          committed.get('status') == 'success' and committed.get('block_index') is not None,
          f"block_index={committed.get('block_index')}")

    record = contract.queryTransaction(tx_id)
    check("Chain.queryTransaction sees the commit",
          record is not None and record.get('status') == 'committed',
          str(record.get('status')) if record else "missing")

    check("Chain state is shared between API processes",
          any(tx.get('tx_id') == tx_id
              for tx in peer_contract.listTransactions(status='committed', limit=500)),
          f"peer tx_id={tx_id}")

    ids = [contract.createTransaction('sdkBatch', ['batch', i])['tx_id'] for i in range(3)]
    batch = contract.submitTransactions(ids)
    committed = batch.get('committed_transactions') or []
    check("Chain.submitTransactions commits a batch as one block",
          sorted(committed) == sorted(ids) and batch.get('block_index') is not None,
          f"committed={len(committed)} block={batch.get('block_index')}")

    check("Chain.submitTransactions tolerates an empty list",
          contract.submitTransactions([]).get('committed_transactions') == [])

    persisted = contract.pullTransaction('sdkPersisted', ['persist', suffix], persist=True)
    pending_after = [tx.get('tx_id') for tx in contract.listPending()]
    check("Chain.pullTransaction persist goes to the ledger, not the local queue",
          bool(persisted) and persisted in pending_after
          and persisted not in [tx['tx_id'] for tx in sdk.pending_transactions],
          f"tx_id={persisted} pending={len(pending_after)}")

    result = contract.commitTransaction(persisted)
    check("Chain.commitTransaction resolves a ledger transaction",
          (result or {}).get('status') == 'success'
          and contract.queryTransaction(persisted).get('status') == 'committed',
          str((result or {}).get('message')))

    local = contract.pullTransaction('sdkLocal', ['local', suffix])
    contract.commitTransaction()
    check("Chain local queue still commits",
          contract.queryTransaction(local) is not None, f"tx_id={local}")

    check("Chain.commitTransaction of an unknown id is reported, not raised",
          contract.commitTransaction('no-such-transaction') is None)

    check("Chain.queryTransaction of an unknown id returns None",
          contract.queryTransaction('no-such-transaction') is None)

    recent = contract.listTransactions(status='committed', limit=5)
    check("Chain.listTransactions status and limit filters",
          0 < len(recent) <= 5 and all(t.get('status') == 'committed' for t in recent),
          f"rows={len(recent)}")

    typed = contract.listTransactions(transaction_type='sdkBatch')
    check("Chain.listTransactions type filter",
          typed and all(t.get('transaction_type') == 'sdkBatch'
                        and t.get('type') == 'sdkBatch' for t in typed), f"rows={len(typed)}")

    window = contract.listTransactions(limit=3, offset=3)
    check("Chain.listTransactions offset", len(window) == 3, f"rows={len(window)}")

    blocks = contract.listBlocks(limit=5)
    heights = [b.get('block_index') for b in blocks]
    check("Chain.listBlocks", bool(blocks) and all(h is not None for h in heights),
          f"heights={heights}")

    info = contract.chainInfo()
    check("Chain.chainInfo",
          info.get('status') == 'success' and 'height' in info and 'committed' in info,
          f"height={info.get('height')} committed={info.get('committed')} "
          f"pending={info.get('pending')}")


# -----------------------------------------------------------------------------
# CaaS jobs

def test_calc(sdk, peer, timeout=600):
    calc = sdk.CaaS.Calc()

    supported = calc.sectors()
    check("Calc.sectors", len(supported) >= 9, f"sectors={sorted(supported)}")

    stats = calc.queue_stats()
    check("Calc.queue_stats",
          stats.get('status') == 'success' and 'claimable' in stats and 'counts' in stats,
          f"queued={stats.get('queued')} running={stats.get('running')} "
          f"workers={stats.get('workers')}")

    workers = calc.list_workers()
    check("Calc.list_workers",
          len(workers) >= 2 and all(w.get('worker_id') for w in workers),
          f"workers={[w.get('worker_id') for w in workers]}")

    reap = calc.reap()
    check("Calc.reap", reap.get('status') == 'success' and 'requeued' in reap,
          f"requeued={len(reap.get('requeued') or [])}")

    task_id = 'sdk-job-' + uuid.uuid4().hex[:8]
    started = time.time()
    returned = calc.run('power', task_id=task_id, priority=120, max_attempts=1)
    check("Calc.run honours a caller chosen job id", returned == task_id, f"task_id={returned}")

    again = calc.run('power', task_id=task_id)
    check("Calc.run de-duplicates a resubmitted job", again == task_id,
          f"job_status kept as existing")

    task = calc.wait(task_id, timeout=timeout, poll=3)
    outputs = [p for p in (task.get('result_paths') or []) if os.path.exists(p)]
    check("Calc.run/wait executes a real job",
          task.get('status') == 'completed' and bool(outputs),
          f"status={task.get('status')} exit={task.get('exit_code')} "
          f"outputs={len(outputs)} {round(time.time() - started, 1)}s")

    listing = calc.list_jobs(sector='power', limit=100)
    check("Calc.list_jobs sector filter",
          any(j.get('id') == task_id for j in listing)
          and all(j.get('sector') == 'power' for j in listing),
          f"rows={len(listing)}")

    page = calc.list_jobs_page(status='completed', limit=5)
    check("Calc.list_jobs_page reports counts",
          len(page.get('jobs') or []) <= 5 and isinstance(page.get('counts'), dict)
          and page.get('limit') == 5,
          f"counts={page.get('counts')}")

    log = calc.log(task_id, lines=20)
    check("Calc.log", isinstance(log, str) and bool(log.strip()),
          f"chars={len(log)}")

    paths = calc.result_paths(task_id)
    check("Calc.result_paths", bool(paths) and all(isinstance(p, str) for p in paths),
          f"paths={len(paths)}")

    retried = calc.retry(task_id)
    check("Calc.retry requeues a finished job", retried is True, f"retried={retried}")
    task = calc.wait(task_id, timeout=timeout, poll=3)
    check("Calc.retry result runs again", task.get('status') == 'completed',
          f"status={task.get('status')} attempts={task.get('attempts')}")

    victim = 'sdk-cancel-' + uuid.uuid4().hex[:8]
    calc.run('power', task_id=victim)
    refused = calc.retry(victim)
    mid_status = calc.status(victim).get('status')
    check("Calc.retry refuses a job that has not finished",
          refused is False or mid_status in ('completed', 'failed', 'cancelled'),
          f"retried={refused} status={mid_status}")

    cancelled = calc.cancel(victim)
    final = calc.status(victim).get('status')
    # cancel only ever succeeds on a queued row, so the answer and the stored
    # status have to agree on which side of the claim the job was
    check("Calc.cancel matches the queued window",
          (cancelled and final == 'cancelled')
          or (not cancelled and final in ('running', 'completed', 'failed')),
          f"cancelled={cancelled} status={final}")

    reported = 'sdk-report-' + uuid.uuid4().hex[:8]
    first = calc.report(reported, status='sdk observed', result='external worker said so')
    second = calc.report(reported, status='sdk observed', result='updated by PUT',
                         update=True)
    job = calc.status(reported)
    check("Calc.report stores an externally reported task",
          first.get('task_id') == reported and job.get('status') == 'submitted'
          and second.get('status') == 'success'
          and 'updated by PUT' in str(job.get('tail_log')),
          f"status={job.get('status')} tail={str(job.get('tail_log'))[:24]}")

    check("Reported task is visible from the other API process",
          peer.CaaS.Calc().status(reported).get('sector') == job.get('sector'),
          f"sector={job.get('sector')}")

    check("Calc.status of an unknown job surfaces the 404",
          _raises_not_found(sdk, lambda: calc.status('no-such-job')))


# -----------------------------------------------------------------------------
# MOVES mock

def test_moves(sdk):
    moves = sdk.CaaS.MOVES()

    fetched = moves.fetch_emission_factors('sdk_scenario')
    check("MOVES.fetch_emission_factors (GET)",
          fetched.get('scenario_id') == 'sdk_scenario'
          and len(fetched.get('emission_factors') or {}) >= 7,
          f"factors={len(fetched.get('emission_factors') or {})}")

    city = sdk.DaaS.Dataset.City().load_data('beijing', 2020)
    ef = moves.calc(city.vehicle.vpop, city.vehicle.age, city.vehicle.vmt,
                    city.vehicle.road, city.vehicle.fuel, city.traffic.speed, city.met)
    check("MOVES.calc end to end", isinstance(ef, dict) and len(ef) >= 7,
          f"factors={len(ef) if isinstance(ef, dict) else ef}")


# -----------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:5000')
    parser.add_argument('--peer-url', default='http://127.0.0.1:5001')
    parser.add_argument('--skip-calc', action='store_true',
                        help='Skip the real sector calculation checks')
    args = parser.parse_args()

    sdk = load_sdk(args.base_url)
    peer = load_sdk(args.peer_url)

    print(f"== SDK transport against {args.base_url} ==")
    test_transport(sdk)

    print("== SDK DaaS dataset checks ==")
    daas = test_datasets(sdk)
    test_dataset_writes(sdk, daas)

    print("== SDK ledger checks ==")
    test_chain(sdk, peer)

    if args.skip_calc:
        print("== SDK MOVES checks ==")
        test_moves(sdk)
    else:
        print("== SDK CaaS job checks ==")
        test_calc(sdk, peer)
        print("== SDK MOVES checks ==")
        test_moves(sdk)

    failed = [r for r in RESULTS if r[0] == 'FAIL']
    print("\n================ SUMMARY ================")
    for status, name, detail in RESULTS:
        print(f"{status:4s} {name}" + (f" | {detail}" if detail else ""))
    print(f"Total: {len(RESULTS)}, Passed: {len(RESULTS) - len(failed)}, Failed: {len(failed)}")
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
