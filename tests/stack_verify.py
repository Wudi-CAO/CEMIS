"""End-to-end check of the multi process CaaS stack over plain HTTP.

Nothing here imports the server code: the point is that a client (and a server
process that started later) can only reach what is stored in the database.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

# Every API process of the stack under test; the same checks run against all of them
# because the point of the exercise is that none of them holds state of its own.
BASES = [b.strip().rstrip("/") for b in os.environ.get(
    "CEMIS_STACK_BASES",
    "http://127.0.0.1:5000,http://127.0.0.1:5001").split(",") if b.strip()]
NEW_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  | " + str(detail) if detail else ""))
    return bool(ok)


def call(base, path, method="GET", body=None, tries=6):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    last = None
    for _ in range(tries):
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as e:
            last = e
            time.sleep(2)
    raise SystemExit("cannot reach %s%s: %s" % (base, path, last))


def wait_for(predicate, timeout=600, poll=3):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(poll)
    return None


def test_shared_state():
    print("\n== a freshly started API process reads what other processes wrote ==")
    jobs = call(BASES[-1], "/api/computing/calc/jobs?limit=50")["jobs"]
    done = [j for j in jobs if j["status"] == "completed"]
    check("earlier jobs are visible after a restart", len(done) >= 9, len(done))
    run_by_worker = [j for j in done if j.get("command")]
    check("the queued jobs were executed by workers, not by the API",
          bool(run_by_worker) and all(j.get("worker_id") for j in run_by_worker),
          sorted({str(j.get("worker_id")) for j in run_by_worker}))
    grid = [j for j in done if j["sector"] == "grid"]
    check("grid produced its files in a per job directory", grid and
          all(os.path.exists(p) and os.path.isfile(p) for p in grid[0]["result_paths"]),
          [os.path.relpath(p, NEW_ROOT) for p in (grid[0]["result_paths"] if grid else [])])
    check("a rerun of grid does not collide with the first result directory",
          len({j["params"]["output-dir"] for j in done if j["sector"] == "grid"}) == len(grid),
          {j["params"]["output-dir"] for j in done if j["sector"] == "grid"})
    one = done[0]
    task = call(BASES[0], "/api/computing/task/%s" % one["id"])["task"]
    check("another API process resolves the same job",
          task["id"] == one["id"] and task["status"] == "completed", task["status"])
    check("the job log tail is available on request",
          bool(call(BASES[1], "/api/computing/task/%s/log" % one["id"]).get("log")))

    blocks = call(BASES[-1], "/api/chaincode/blocks")
    check("the ledger kept its blocks", blocks["committed"] >= 1 and blocks["height"] >= 1, blocks)
    txs = call(BASES[-1], "/api/chaincode/transactions?type=createEmission")["transactions"]
    check("transactions written by another process are queryable", len(txs) >= 1, len(txs))
    stats = call(BASES[-1], "/api/datacenter/datasets/stats")
    check("dataset metadata is shared too", stats["total"] >= 42, stats["total"])


def test_two_workers():
    print("\n== two workers split the work without claiming a job twice ==")
    workers = call(BASES[0], "/api/computing/calc/workers")["workers"]
    live = {w["worker_id"]: w for w in workers}
    check("both workers registered", len(live) >= 2, sorted(live))
    check("the crashed worker is no longer listed as live",
          "wC" not in live or live["wC"]["status"] != "running", live.get("wC"))

    sectors = ["power", "aviation", "heating", "industrial_energy",
               "industrial_process", "agriculture", "roads", "grid"]
    submitted = {}
    for index, sector in enumerate(sectors):
        base = BASES[index % 2]
        resp = call(base, "/api/computing/calc/%s" % sector, "POST",
                    {"id": "multi-%s-%d" % (time.strftime("%H%M%S"), index)})
        submitted[resp["task_id"]] = sector
        check("%s submitted through %s reports queued" % (sector, base.split("//")[1]),
              resp["job_status"] == "queued", resp["job_status"])

    def all_done():
        jobs = {j["id"]: j for j in call(BASES[1], "/api/computing/calc/jobs?limit=80")["jobs"]}
        rows = [jobs.get(k) for k in submitted]
        return rows if rows and all(r and r["status"] in ("completed", "failed") for r in rows) else None

    rows = wait_for(all_done, timeout=600)
    owners = sorted({r["worker_id"] for r in rows}) if rows else []
    check("every concurrent job finished", rows is not None and
          all(r["status"] == "completed" for r in rows),
          None if rows is None else [(r["sector"], r["status"]) for r in rows])
    if rows:
        check("no job was claimed twice", all(r["attempts"] == 1 for r in rows),
              sorted({r["attempts"] for r in rows}))
        check("both workers did part of the work", len(owners) >= 2, owners)
        grids = [r for r in rows if r["sector"] == "grid"]
        first = [j for j in call(BASES[1], "/api/computing/calc/jobs?limit=80")["jobs"]
                 if j["sector"] == "grid" and j["status"] == "completed"]
        dirs = {g["params"]["output-dir"] for g in first}
        check("two grid runs got two result directories", len(dirs) == len(first),
              sorted(dirs))
        check("both grid runs produced their files",
              all(os.path.isfile(p) for g in first for p in g["result_paths"]),
              len(grids))
    after = {w["worker_id"]: w for w in call(BASES[0], "/api/computing/calc/workers")["workers"]}
    check("the worker registry counts what each process finished",
          bool(owners) and all(after.get(k, {}).get("processed", 0) > 0 for k in owners),
          {k: after[k].get("processed") for k in after})


def main():
    if not check("all API processes answer", all(
            call(b, "/api/computing/calc/sectors").get("status") == "success" for b in BASES)):
        return 1
    test_shared_state()
    test_two_workers()
    print("\n%d/%d checks passed" % (sum(RESULTS), len(RESULTS)))
    print("MULTI PROCESS STACK: " + ("PASS" if all(RESULTS) else "FAIL"))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
