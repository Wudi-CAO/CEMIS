"""Verify JobRepository / LedgerRepository, including cross-process claim races."""
import logging
import multiprocessing
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_ROOT = os.path.abspath(os.path.join(HERE, ".."))
# a fresh clone has no scratch directory yet
os.makedirs(os.path.join(NEW_ROOT, "output", "tmp"), exist_ok=True)
sys.path.insert(0, os.path.join(NEW_ROOT, "src", "cloud"))

from db import Database, schema, utcnow  # noqa: E402
from services.store import (  # noqa: E402
    JobRepository, LedgerRepository, QUEUED, RUNNING, COMPLETED, FAILED)

DB_PATH = os.path.join(NEW_ROOT, "output", "tmp", "store_test.db")

# The queue and ledger SQL has two dialect branches, so the same assertions are run
# against SQLite by default and against a real server when CEMIS_TEST_BACKEND=mysql
# is set together with the usual CEMIS_DB_* connection variables.
BACKEND = os.environ.get("CEMIS_TEST_BACKEND", "sqlite").strip().lower()

results = []
_open_dbs = []

# keep the repository log output off stderr so PowerShell does not flag it
logging.basicConfig(level=logging.WARNING, stream=sys.stdout)


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  | " + str(detail) if detail else ""))


def open_db():
    """One connection to the storage under test (registered for cleanup)."""
    if BACKEND == "mysql":
        # the same factory the services use, so driver workarounds are exercised
        db = Database.from_config()
    else:
        db = Database("sqlite", sqlite_path=DB_PATH)
    _open_dbs.append(db)
    return db


def wipe(db):
    """Empty the tables so a persistent server starts where the file did."""
    for table in schema.tables():
        db.execute("DELETE FROM %s" % table)


def fresh_db():
    while _open_dbs:
        try:
            _open_dbs.pop().close()
        except Exception:
            pass
    if BACKEND == "mysql":
        db = open_db()
        db.init_schema()
        wipe(db)
        print("store under test: mysql %s" % db.server_version())
        return db
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    for suffix in ("-wal", "-shm"):
        path = DB_PATH + suffix
        if os.path.exists(path):
            os.remove(path)
    db = open_db()
    db.init_schema()
    return db


def worker_claim(worker_id, count, out_queue):
    """Runs in its own process: claim jobs until none is free."""
    db = open_db()
    repo = JobRepository(db, lease_seconds=600)
    taken = []
    for _ in range(count):
        job = repo.claim(worker_id)
        if not job:
            break
        taken.append(job["id"])
        time.sleep(0.01)
    out_queue.put(taken)


def test_single_process():
    print("\n== JobRepository: single process semantics ==")
    db = fresh_db()
    repo = JobRepository(db, lease_seconds=60, max_attempts=2)

    for i in range(3):
        repo.create("job-%d" % i, "roads", "roads_GHG",
                    params={"input-dir": "data/x"}, command=["python", "-m", "x"],
                    result_paths=["output/a.gpkg"], log_path="output/a.log")

    check("create stores queued rows", repo.stats().get("queued") == 3, repo.stats())

    first = repo.claim("w-1")
    check("claim returns a job", first is not None and first["status"] == RUNNING, first)
    check("claim records owner and lease",
          first["worker_id"] == "w-1" and first["attempts"] == 1
          and first["lease_expires_at"] > utcnow() and first["started_at"],
          {k: first[k] for k in ("worker_id", "attempts", "lease_expires_at")})

    second = repo.claim("w-2")
    third = repo.claim("w-3")
    check("concurrent claims take different jobs",
          len({first["id"], second["id"], third["id"]}) == 3,
          [first["id"], second["id"], third["id"]])
    check("queue drains", repo.claim("w-4") is None)

    check("cancel only affects queued", repo.cancel("job-0") is False)

    old_lease = first["lease_expires_at"]
    time.sleep(0.01)
    check("heartbeat extends lease", repo.heartbeat(first["id"], "w-1")
          and repo.get(first["id"])["lease_expires_at"] > old_lease)
    check("heartbeat rejected for non owner", repo.heartbeat(first["id"], "w-2") is False)

    check("finish rejected for non owner",
          repo.finish(first["id"], "w-2", COMPLETED, exit_code=0) is False)
    check("owner can finish",
          repo.finish(first["id"], "w-1", COMPLETED, exit_code=0,
                      result_paths=["out.gpkg"], tail_log="done") is True)
    done = repo.get(first["id"])
    check("finish stores outcome", done["status"] == COMPLETED and done["exit_code"] == 0
          and done["result_paths"] == ["out.gpkg"] and done["tail_log"] == "done",
          {k: done[k] for k in ("status", "exit_code", "result_paths")})

    check("finish rejects non terminal status",
          _raises(lambda: repo.finish(second["id"], "w-2", RUNNING)))

    check("retry puts a terminal job back", repo.retry(first["id"])
          and repo.get(first["id"])["status"] == QUEUED
          and repo.get(first["id"])["attempts"] == 0)


def _raises(fn):
    try:
        fn()
        return False
    except ValueError:
        return True


def test_lease_recovery():
    print("\n== JobRepository: crashed worker recovery ==")
    db = open_db()
    db.execute("DELETE FROM jobs")
    repo = JobRepository(db, lease_seconds=1, max_attempts=3)

    repo.create("crash-1", "grid", "grid_GHG")
    job = repo.claim("w-dead")
    check("claimed with short lease", job and job["id"] == "crash-1")

    # simulate the owner dying: nobody heartbeats
    time.sleep(1.4)
    recovered = repo.requeue_expired()
    check("expiry 1 requeued (attempt 1 of 3)", recovered["requeued"] == ["crash-1"],
          recovered)

    check("requeued job is claimable again", repo.claim("w-new") is not None)
    time.sleep(1.4)
    second = repo.requeue_expired()
    check("expiry 2 requeued (attempt 2 of 3)", second["requeued"] == ["crash-1"], second)

    check("third claim goes through", repo.claim("w-doomed") is not None)
    time.sleep(1.4)
    third = repo.requeue_expired()
    check("exhausted attempts moves job to failed", third["failed"] == ["crash-1"], third)
    check("failed job keeps its error", "lease expired" in (repo.get("crash-1")["error"] or ""),
          repo.get("crash-1")["error"])
    check("a failed job is never claimed again", repo.claim("w-last") is None)


def test_multiprocess_race():
    print("\n== JobRepository: cross-process claim race (the multi worker case) ==")
    db = fresh_db()
    repo = JobRepository(db, lease_seconds=600)
    total = 24
    for i in range(total):
        repo.create("race-%02d" % i, "power", "power_GHG", priority=100)
    db.close()

    queue = multiprocessing.Queue()
    procs = [multiprocessing.Process(target=worker_claim, args=("w-%d" % p, total, queue))
             for p in range(6)]
    for p in procs:
        p.start()
    taken = []
    for _ in procs:
        taken.extend(queue.get(timeout=60))
    for p in procs:
        p.join(timeout=60)

    check("every job claimed exactly once across 6 processes",
          sorted(taken) == sorted("race-%02d" % i for i in range(total))
          and len(taken) == len(set(taken)),
          "claims=%d unique=%d" % (len(taken), len(set(taken))))

    db = open_db()
    repo = JobRepository(db, lease_seconds=600)
    statuses = repo.stats()
    check("database agrees with the claim count", statuses.get(RUNNING) == total, statuses)
    owners = {row["worker_id"] for row in repo.list(status=RUNNING, limit=total)}
    check("more than one process actually did work", len(owners) > 1, sorted(owners))
    check("attempts incremented once per job",
          all(row["attempts"] == 1 for row in repo.list(limit=total)))


def test_ledger():
    print("\n== LedgerRepository: blocks, idempotency, restart ==")
    db = open_db()
    ledger = LedgerRepository(db)

    r1 = ledger.submit([{"tx_id": "a", "transaction_type": "createEmission",
                         "data": {"CO2": 1.5}}])
    r2 = ledger.submit([{"tx_id": "b", "transaction_type": "createActivity",
                         "data": {"v": 2}},
                        {"tx_id": "c", "transaction_type": "createFactor",
                         "data": {"v": 3}}])
    check("block index increases per commit call",
          (r1["block_index"], r2["block_index"]) == (1, 2), (r1, r2))
    check("both txs of one call share a block",
          ledger.get("b")["block_index"] == ledger.get("c")["block_index"] == 2)

    dup = ledger.submit([{"tx_id": "d", "transaction_type": "createEmission",
                          "data": {"CO2": 9}, "idempotency_key": "key-d"}])
    again = ledger.submit([{"tx_id": "e", "transaction_type": "createEmission",
                            "data": {"CO2": 9}, "idempotency_key": "key-d"}])
    check("idempotency key deduplicates a resubmit",
          again["duplicates"] == ["key-d"] and again["committed"] == []
          and ledger.get("e") is None, again)
    check("first submit of that key went through", dup["committed"] == ["d"])

    pending = ledger.create_pending("createEmission", {"CO2": 42})["tx_id"]
    check("pending stays pending", ledger.get(pending)["status"] == "pending")
    committed = ledger.commit_ids([pending])
    check("commit_ids flips and blocks it",
          committed["committed"] == [pending] and ledger.get(pending)["status"] == "committed")
    check("commit_ids ignores a transaction that is already committed",
          ledger.commit_ids([pending])["committed"] == [])

    keyed = ledger.create_pending("createEmission", {"CO2": 7}, idempotency_key="key-p")
    replay = ledger.create_pending("createEmission", {"CO2": 7}, idempotency_key="key-p")
    check("create_pending replays an idempotency key instead of raising",
          replay["tx_id"] == keyed["tx_id"] and ledger.get(keyed["tx_id"])["status"] == "pending",
          "tx_id=%s" % keyed["tx_id"])

    rows = ledger.list(tx_type="createEmission")
    check("filter by transaction type", all(r["transaction_type"] == "createEmission" for r in rows),
          [r["tx_id"] for r in rows])
    check("log order is insertion order",
          [r["seq"] for r in ledger.list()] == sorted(r["seq"] for r in ledger.list()))
    check("blocks summary groups", len(ledger.blocks()) >= 3, ledger.blocks())

    # restart: close the handle and reopen the same store
    before = ledger.count()
    db.close()
    reopened = LedgerRepository(open_db())
    check("ledger survives a process restart",
          reopened.count() == before and reopened.get("a")["payload"] == {"CO2": 1.5},
          "count=%d" % before)


def main():
    if sys.platform == "win32":
        multiprocessing.set_start_method("spawn", force=True)
    test_single_process()
    test_lease_recovery()
    test_multiprocess_race()
    test_ledger()
    print("\n%d/%d checks passed" % (sum(results), len(results)))
    print("STORE LAYER: " + ("PASS" if all(results) else "FAIL"))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
