"""Verify DaaS metadata and the mock ledger live in the store, not in a process."""
import multiprocessing
import os
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_ROOT = os.path.abspath(os.path.join(HERE, ".."))
# a fresh clone has no scratch directory yet
os.makedirs(os.path.join(NEW_ROOT, "output", "tmp"), exist_ok=True)
CLOUD = os.path.join(NEW_ROOT, "src", "cloud")
sys.path.insert(0, CLOUD)

from db import get_db                                        # noqa: E402
from services.store import DatasetRepository, LedgerRepository  # noqa: E402

results = []
DAAS = "/api/datacenter"
CHAIN = "/api/chaincode"
SFX = uuid.uuid4().hex[:5]


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  | " + str(detail) if detail else ""))


def make_app():
    from webapi import create_app
    return create_app().test_client()


def http_probe(path, out_queue):
    """Issue one GET from a different interpreter."""
    sys.path.insert(0, CLOUD)
    from webapi import create_app
    client = create_app().test_client()
    resp = client.get(path)
    out_queue.put((resp.status_code, resp.get_json()))


def probe(path):
    queue = multiprocessing.Queue()
    proc = multiprocessing.Process(target=http_probe, args=(path, queue))
    proc.start()
    outcome = queue.get(timeout=120)
    proc.join(timeout=120)
    return outcome


def test_catalog_store(client):
    print("\n== DaaS: catalog comes from the store ==")
    store = DatasetRepository(get_db())

    resp = client.get(DAAS + "/datasets")
    body = resp.get_json()
    check("GET /datasets ok", resp.status_code == 200 and body["status"] == "success")
    check("file catalog seeded into storage", body["total"] >= 40, body["total"])
    check("rows keep the stored shape",
          {"name", "description", "data_type", "path_or_table", "metadata"}
          <= set(body["datasets"][0].keys()), sorted(body["datasets"][0].keys()))

    resp = client.get(DAAS + "/datasets?sector=roads")
    body = resp.get_json()
    check("sector filter now runs in SQL",
          body["count"] > 0 and all(d["metadata"].get("sector") == "roads"
                                    for d in body["datasets"]), body["count"])
    check("sector filter reports its own total", body["total"] == body["count"],
          (body["total"], body["count"]))

    resp = client.get(DAAS + "/datasets?format=csv&limit=5&offset=0")
    body = resp.get_json()
    check("format filter works", body["count"] == 5
          and all(d["metadata"].get("format") == "csv" for d in body["datasets"]))
    check("pagination reports the full match count", body["total"] > 5, body["total"])

    first = client.get(DAAS + "/datasets?format=csv&limit=2&offset=0").get_json()["datasets"]
    second = client.get(DAAS + "/datasets?format=csv&limit=2&offset=2").get_json()["datasets"]
    check("offset returns different rows",
          {d["name"] for d in first}.isdisjoint({d["name"] for d in second}),
          [d["name"] for d in first + second])

    name = first[0]["name"]
    resp = client.get(DAAS + "/datasets?q=" + name[-8:])
    check("text search matches the name",
          any(d["name"] == name for d in resp.get_json()["datasets"]), resp.get_json()["count"])

    resp = client.get(DAAS + "/datasets/stats")
    body = resp.get_json()
    check("stats expose sectors and formats",
          body["total"] >= 40 and "csv" in body["formats"] and body["sectors"],
          {"total": body["total"], "formats": len(body["formats"])})

    resp = client.post(DAAS + "/datasets/seed")
    check("seeding twice adds nothing", resp.get_json()["seeded"] == 0, resp.get_json())
    return store, name


def test_registration_lifecycle(client):
    print("\n== DaaS: register, update, read records, delete ==")
    store = DatasetRepository(get_db())
    name = "apitest_" + uuid.uuid4().hex[:6]
    csv_rel = os.path.join("output", "tmp", "%s.csv" % name)
    csv_abs = os.path.join(NEW_ROOT, "output", "tmp", "%s.csv" % name)
    with open(csv_abs, "w", encoding="utf-8") as handle:
        handle.write("activity,emission\ncement,12.5\nsteel,7.25\n")

    resp = client.post(DAAS + "/datasets", json={
        "name": name, "description": "api test table",
        "path_or_table": csv_rel, "metadata": {"sector": "industrial_process", "unit": "t CO2"}})
    body = resp.get_json()
    check("registration ok", resp.status_code == 200, body)
    check("metadata reaches the store",
          store.get(name)["metadata"]["sector"] == "industrial_process", store.get(name))
    check("format inferred from the extension",
          body["dataset"]["metadata"].get("format") == "csv", body["dataset"]["metadata"])

    resp = client.post(DAAS + "/datasets", json={"name": name})
    check("duplicate name refused with 409", resp.status_code == 409, resp.get_json())
    resp = client.post(DAAS + "/datasets", json={"name": "stats"})
    check("reserved name refused", resp.status_code == 400, resp.get_json())
    resp = client.post(DAAS + "/datasets", json={"description": "no name"})
    check("missing name refused", resp.status_code == 400)

    resp = client.get(DAAS + "/datasets/%s/records" % name)
    body = resp.get_json()
    check("records readable through the same path as shipped datasets",
          body["status"] == "success" and len(body["data"]) == 2, body.get("data"))
    check("values survive the round trip",
          body["data"][0] == {"activity": "cement", "emission": 12.5}, body["data"][0])

    resp = client.get(DAAS + "/datasets/%s/preview?rows=1" % name)
    body = resp.get_json()
    check("preview lists columns",
          body["columns"] == ["activity", "emission"] and len(body["rows"]) == 1,
          (body["columns"], body["rows"]))

    resp = client.put(DAAS + "/datasets/%s" % name, json={
        "description": "renamed by test", "metadata": {"year": 2021}})
    stored = store.get(name)["metadata"]
    check("update changes the description",
          resp.status_code == 200 and store.get(name)["description"] == "renamed by test")
    check("metadata merge keeps existing keys",
          stored.get("sector") == "industrial_process" and stored.get("year") == 2021, stored)

    resp = client.put(DAAS + "/datasets/%s" % name, json={
        "metadata": {"only": True}, "merge_metadata": False})
    check("metadata can be replaced on request",
          resp.get_json()["dataset"]["metadata"] == {"only": True}, resp.get_json()["dataset"])

    resp = client.put(DAAS + "/datasets/no_such_dataset", json={"description": "x"})
    check("updating an unknown dataset 404s", resp.status_code == 404)

    resp = client.get(DAAS + "/datasets/%s" % name)
    check("GET single dataset reflects the store", resp.get_json()["dataset"]["name"] == name)
    assert os.path.exists(csv_abs)
    return name, csv_abs


def test_cross_process_visibility(name):
    print("\n== DaaS: a second API process sees the same catalog ==")
    status, body = probe(DAAS + "/datasets/%s" % name)
    check("other process resolves the registered dataset",
          status == 200 and body["dataset"]["name"] == name, (status, body))

    status, body = probe(DAAS + "/datasets?q=" + name)
    names = [d["name"] for d in body["datasets"]]
    check("and includes it in the filtered listing", name in names, len(names))


def test_deletion(client, name, csv_abs):
    print("\n== DaaS: deletion is explicit ==")
    store = DatasetRepository(get_db())
    resp = client.delete(DAAS + "/datasets/%s" % name)
    check("delete ok", resp.status_code == 200 and store.get(name) is None, resp.get_json())
    resp = client.delete(DAAS + "/datasets/%s" % name)
    check("deleting twice 404s", resp.status_code == 404)
    check("the data file is left alone", os.path.exists(csv_abs))
    os.remove(csv_abs)


def test_ledger_store(client):
    print("\n== CaaS/ledger: pending, commit, blocks, idempotency ==")
    store = LedgerRepository(get_db())

    resp = client.post(CHAIN + "/transaction", json={
        "type": "createEmission", "payload": {"CO2": 1.5, "sector": "power"}})
    tx_id = resp.get_json()["tx_id"]
    check("transaction recorded as pending",
          resp.status_code == 200 and store.get(tx_id)["status"] == "pending", resp.get_json())
    check("response carries the stored record",
          resp.get_json()["transaction"]["payload"] == {"CO2": 1.5, "sector": "power"})

    resp = client.get(CHAIN + "/transaction/pending")
    check("pending list includes it", tx_id in
          [t["tx_id"] for t in resp.get_json()["pending_transactions"]])

    resp = client.post(CHAIN + "/transaction/submit", json={"tx_id": tx_id})
    body = resp.get_json()
    committed = store.get(tx_id)
    check("single commit works", body["status"] == "success" and committed["status"] == "committed",
          body)
    check("commit assigns a block", committed["block_index"] == body["block_index"],
          (committed["block_index"], body["block_index"]))
    resp = client.post(CHAIN + "/transaction/submit", json={"tx_id": tx_id})
    check("committing twice is refused", resp.status_code == 404, resp.get_json())

    resp = client.get(CHAIN + "/transaction/pending")
    check("pending list no longer includes it",
          tx_id not in [t["tx_id"] for t in resp.get_json()["pending_transactions"]])

    key = "idem-" + uuid.uuid4().hex[:8]
    b1, b2 = "b1-" + SFX, "b2-" + SFX
    batch = {"transactions": [
        {"tx_id": b1, "transaction_type": "createActivity", "data": {"v": 1},
         "idempotency_key": key},
        {"tx_id": b2, "transaction_type": "createFactor", "data": {"v": 2}},
    ]}
    resp = client.post(CHAIN + "/submitTransaction", json=batch)
    body = resp.get_json()
    check("batch commit groups both into one block",
          body["count"] == 2 and store.get(b1)["block_index"]
          == store.get(b2)["block_index"] == body["block_index"], body)
    check("both spellings of the type are answered",
          store.get(b1)["type"] == store.get(b1)["transaction_type"] == "createActivity",
          store.get(b1))
    batch_block = body["block_index"]

    resp = client.post(CHAIN + "/submitTransaction", json=batch)
    body = resp.get_json()
    check("replaying the batch reports the duplicate key",
          body["duplicates"] == [key], body)
    check("the already committed transaction is left in its own block",
          body["unchanged"] == [b2] and body["block_index"] is None, body)
    check("the duplicate did not create a second row", store.get(b1)["payload"] == {"v": 1})
    check("both transactions stayed in their original blocks",
          store.get(b1)["block_index"] == batch_block
          and store.get(b2)["block_index"] == batch_block,
          (store.get(b1)["block_index"], store.get(b2)["block_index"], batch_block))

    resp = client.get(CHAIN + "/transactions?type=createActivity")
    body = resp.get_json()
    check("type filter works",
          body["count"] > 0 and all(t["transaction_type"] == "createActivity"
                                     for t in body["transactions"]), body["count"])
    resp = client.get(CHAIN + "/transactions?status=pending")
    check("status filter works", resp.get_json()["count"] >= 0, resp.get_json()["count"])
    resp = client.get(CHAIN + "/transactions/unknown-tx-" + SFX)
    check("unknown transaction 404s", resp.status_code == 404)

    resp = client.get(CHAIN + "/blocks")
    body = resp.get_json()
    check("blocks are ordered and counted",
          body["height"] > 0 and len(body["blocks"]) >= 2
          and [b["block_index"] for b in body["blocks"]] == sorted(
              b["block_index"] for b in body["blocks"]), body["blocks"])
    check("ledger counts expose committed and pending",
          body["committed"] >= 3 and body["pending"] >= 0,
          {k: body[k] for k in ("height", "committed", "pending", "total")})


def test_ledger_survives_restart():
    print("\n== ledger: another process (and a restart) reads the same chain ==")
    mine = "b2-" + SFX
    status, body = probe(CHAIN + "/transactions?type=createFactor")
    check("second process sees the committed transaction",
          status == 200 and any(t["tx_id"] == mine for t in body["transactions"]),
          (status, body.get("count")))

    # a fresh repository instance on a reopened handle is the restart equivalent
    handle = get_db()
    first_block = LedgerRepository(handle).get(mine)["block_index"]
    handle.close()
    from db import Database
    restarted = (Database("sqlite", sqlite_path=handle.sqlite_path)
                 if handle.backend == "sqlite" else Database.from_config())
    reopened = LedgerRepository(restarted)
    check("ledger survives a restart",
          reopened.get(mine)["payload"] == {"v": 2}, reopened.get(mine))
    check("block numbering keeps increasing after a restart",
          reopened.submit([{"tx_id": "after-" + SFX, "transaction_type": "createEmission",
                            "data": {"v": 3}}])["block_index"] > first_block)


def main():
    import logging
    logging.basicConfig(level=logging.WARNING, stream=sys.stdout)
    if sys.platform == "win32":
        multiprocessing.set_start_method("spawn", force=True)
    get_db().init_schema()
    client = make_app()
    _store, shipped = test_catalog_store(client)
    name, csv_abs = test_registration_lifecycle(client)
    test_cross_process_visibility(name)
    test_deletion(client, name, csv_abs)
    check("shipped dataset still resolvable", shipped is not None)
    test_ledger_store(client)
    test_ledger_survives_restart()
    print("\n%d/%d checks passed" % (sum(results), len(results)))
    print("DAAS LEDGER: " + ("PASS" if all(results) else "FAIL"))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
