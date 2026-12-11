"""Lease expiry recovery against the running multi process stack.

A worker that is killed mid job cannot clean up after itself, so this script
plants the database state such a death leaves behind - a running job whose owner
stopped heartbeating - and then checks that a live worker takes the job over and
that the dead owner can no longer write to the row.
"""
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_ROOT = os.path.abspath(os.path.join(HERE, ".."))

# Which stack to attack: the script writes plant rows into the very store the running
# workers read, so the connection settings have to be the ones the stack started with.
BASE = os.environ.get("CEMIS_STACK_BASE", "http://127.0.0.1:5001").rstrip("/")
BACKEND = (os.environ.get("CEMIS_DB_BACKEND") or "").strip().lower()
DB_PATH = os.environ.get("CEMIS_DB_SQLITE_PATH") or os.path.join(NEW_ROOT, "data", "cemis_e2e.db")
if BACKEND != "mysql":
    os.environ["CEMIS_DB_BACKEND"] = "sqlite"
    os.environ["CEMIS_DB_SQLITE_PATH"] = DB_PATH
sys.path.insert(0, os.path.join(NEW_ROOT, "src", "cloud"))

from db import get_db, utcnow, plus_seconds                        # noqa: E402
from services.calc import sectors                                  # noqa: E402
from services.store import JobRepository, RUNNING, COMPLETED       # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  | " + str(detail) if detail else ""))
    return bool(ok)


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    handle = get_db()
    repo = JobRepository(handle)
    job_id = "chaos-%d" % int(time.time())

    command, args = sectors.build_command("power", None, job_id)
    repo.create(job_id, "power", sectors.SECTOR_JOBS["power"]["module"], params=args,
                command=command, result_paths=sectors.result_paths("power", args),
                log_path=sectors.log_path("power", job_id), max_attempts=2,
                status=RUNNING, worker_id="ghost-worker", started_at=utcnow())
    # the state a killed owner leaves: one attempt spent, lease already expired
    handle.execute(
        "UPDATE jobs SET attempts = 1, heartbeat_at = ?, lease_expires_at = ? WHERE id = ?",
        (plus_seconds(-400), plus_seconds(-300), job_id))
    row = repo.get(job_id)
    check("the abandoned row looks owned",
          row["status"] == RUNNING and row["worker_id"] == "ghost-worker",
          (row["status"], row["worker_id"], row["lease_expires_at"]))
    check("and it is expired", row["lease_expires_at"] < utcnow(), row["lease_expires_at"])

    task = None
    deadline = time.time() + 300
    while time.time() < deadline:
        task = get("/api/computing/task/%s" % job_id)["task"]
        if task["status"] == COMPLETED or (task["worker_id"] not in (None, "ghost-worker")
                                           and task["attempts"] == 2):
            break
        time.sleep(3)

    check("a live worker took the job over", task and task["worker_id"] != "ghost-worker",
          None if task is None else (task["status"], task["worker_id"]))
    registered = {w["worker_id"] for w in get("/api/computing/calc/workers")["workers"]}
    check("the takeover was performed by a registered worker",
          task["worker_id"] in registered, (task["worker_id"], sorted(registered)))
    check("the expired attempt and the retry are both counted", task["attempts"] == 2,
          task["attempts"])
    check("the job finished on the second attempt", task["status"] == COMPLETED,
          (task["status"], task["exit_code"]))
    check("its output was written once", os.path.exists(task["result_paths"][0]),
          task["result_paths"][0])

    stolen = repo.finish(job_id, "ghost-worker", COMPLETED, exit_code=-1,
                         error="the dead worker reports back")
    after = repo.get(job_id)
    check("the dead owner cannot rewrite the row", not stolen and after["worker_id"] != "ghost-worker",
          (stolen, after["worker_id"], after["exit_code"]))
    check("and cannot change its outcome",
          after["status"] == COMPLETED and after["exit_code"] == 0, after["exit_code"])
    print("\n%d/%d checks passed" % (sum(RESULTS), len(RESULTS)))
    print("LEASE TAKEOVER: " + ("PASS" if all(RESULTS) else "FAIL"))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
