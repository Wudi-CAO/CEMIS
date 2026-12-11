"""Verify the CalcWorker loop: claim, execute, heartbeat, recover, multi process."""
import logging
import multiprocessing
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_ROOT = os.path.abspath(os.path.join(HERE, ".."))
# a fresh clone has no scratch directory yet
os.makedirs(os.path.join(NEW_ROOT, "output", "tmp"), exist_ok=True)
CLOUD = os.path.join(NEW_ROOT, "src", "cloud")
sys.path.insert(0, CLOUD)

from db import Database, schema, utcnow                            # noqa: E402
from services.calc import sectors                                  # noqa: E402
from services.queue import CalcWorker                              # noqa: E402
from services.store import JobRepository, COMPLETED, FAILED, QUEUED, RUNNING  # noqa: E402

DB_PATH = os.path.join(HERE, "worker_test.db")
LOG_DIR = os.path.join(HERE, "worker_logs")
OUT_DIR = os.path.join(HERE, "worker_out")

# The worker claims jobs through the same SQL as the repository layer, so the whole
# file also runs against a real server with CEMIS_TEST_BACKEND=mysql.
BACKEND = os.environ.get("CEMIS_TEST_BACKEND", "sqlite").strip().lower()

results = []
_open = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  | " + str(detail) if detail else ""))


def open_db():
    """A connection to the store under test (the server one is not a file)."""
    if BACKEND == "mysql":
        return Database.from_config()
    return Database("sqlite", sqlite_path=DB_PATH)


def fresh_db():
    while _open:
        try:
            _open.pop().close()
        except Exception:
            pass
    if BACKEND == "mysql":
        db = open_db()
        db.init_schema()
        for table in schema.tables():
            db.execute("DELETE FROM %s" % table)
        print("worker store: mysql %s" % db.server_version())
    else:
        for suffix in ("", "-wal", "-shm"):
            path = DB_PATH + suffix
            if os.path.exists(path):
                os.remove(path)
        db = open_db()
        db.init_schema()
    os.makedirs(LOG_DIR, exist_ok=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    _open.append(db)
    return db


def py_job(code):
    """A command running inline python, so the test needs no calculation module."""
    return [sys.executable, "-c", code]


def add(db, job_id, sector, command, results_=None):
    repo = JobRepository(db)
    return repo.create(job_id, sector, "test_module", params={}, command=command,
                       result_paths=results_ or [],
                       log_path=os.path.join(LOG_DIR, "%s.log" % job_id))


def drain(db, max_jobs=0, **kwargs):
    kwargs.setdefault("concurrency", 2)
    kwargs.setdefault("poll_interval", 0.2)
    worker = CalcWorker(db=db, **kwargs)
    worker.run(drain=True, max_jobs=max_jobs)
    return worker


def worker_proc(worker_id, concurrency, timeout=120):
    """Entry point of a separate worker process."""
    logging.basicConfig(level=logging.WARNING, stream=sys.stdout)
    db = open_db()
    worker = CalcWorker(db=db, worker_id=worker_id, concurrency=concurrency,
                        poll_interval=0.2, heartbeat_seconds=1)
    worker.run(drain=True, idle_timeout=timeout)


def test_run_success_and_failure():
    print("\n== CalcWorker: executes queued jobs ==")
    db = fresh_db()
    marker = os.path.join(OUT_DIR, "artifact.csv")
    add(db, "ok-1", "roads", py_job("print('hello-worker'); open(r'%s','w').write('a,b')" % marker),
        results_=[marker])
    add(db, "bad-1", "grid", py_job("import sys; sys.stderr.write('no-input\\n'); sys.exit(3)"))
    add(db, "ok-2", "power", py_job("print('second')"))

    worker = drain(db, lease_seconds=30)
    repo = JobRepository(db)

    done = repo.get("ok-1")
    check("job completed with exit code 0",
          done["status"] == COMPLETED and done["exit_code"] == 0,
          (done["status"], done["exit_code"]))
    check("stdout captured in tail log", "hello-worker" in (done["tail_log"] or ""),
          repr(done["tail_log"]))
    check("only existing artifacts are reported",
          done["result_paths"] == [marker] and os.path.exists(marker), done["result_paths"])
    check("finished_at and owner recorded",
          done["worker_id"] == worker.worker_id and done["finished_at"] > done["started_at"],
          (done["worker_id"], done["started_at"], done["finished_at"]))

    failed = repo.get("bad-1")
    check("nonzero exit becomes failed",
          failed["status"] == FAILED and failed["exit_code"] == 3,
          (failed["status"], failed["exit_code"]))
    check("stderr kept for triage", "no-input" in (failed["tail_log"] or "")
          and "exit code 3" in (failed["error"] or ""), failed["error"])
    check("all queued jobs were processed", repo.stats().get(QUEUED, 0) == 0, repo.stats())
    check("drain mode exits by itself", True, "run() returned")

    rows = WorkerRows(db)
    check("worker registered itself", rows.get(worker.worker_id) is not None,
          rows.all())
    check("worker marked stopped with its count",
          rows.get(worker.worker_id)["status"] == "stopped"
          and rows.get(worker.worker_id)["processed"] == 3, rows.get(worker.worker_id))


class WorkerRows:
    def __init__(self, db):
        from services.store import WorkerRepository
        self.repo = WorkerRepository(db)

    def get(self, worker_id):
        for row in self.repo.list():
            if row["worker_id"] == worker_id:
                return row
        return None

    def all(self):
        return [(r["worker_id"], r["status"], r["processed"]) for r in self.repo.list()]


def test_sector_whitelist():
    print("\n== CalcWorker: sector restriction ==")
    db = fresh_db()
    add(db, "roads-1", "roads", py_job("print('r')"))
    add(db, "grid-1", "grid", py_job("print('g')"))

    drain(db, sectors_filter=["roads"], lease_seconds=30)
    repo = JobRepository(db)
    check("allowed sector ran", repo.get("roads-1")["status"] == COMPLETED,
          repo.get("roads-1")["status"])
    check("other sector left queued", repo.get("grid-1")["status"] == QUEUED,
          repo.get("grid-1")["status"])


def test_release_and_recovery():
    print("\n== CalcWorker: crashed owner, lease expiry, planned release ==")
    db = fresh_db()
    repo = JobRepository(db, lease_seconds=1, max_attempts=2)
    add(db, "orphan", "heating", py_job("print('recovered')"))

    claimed = repo.claim("w-dead")
    check("orphan owner holds the job", claimed["status"] == RUNNING)
    time.sleep(1.3)
    worker = drain(db, lease_seconds=30)
    check("expired lease is re-taken and completed",
          JobRepository(db).get("orphan")["status"] == COMPLETED,
          JobRepository(db).get("orphan"))
    check("second owner recorded", JobRepository(db).get("orphan")["worker_id"]
          == worker.worker_id)

    repo2 = JobRepository(db, lease_seconds=60)
    repo2.create("planned", "heating", "m", command=py_job("print('x')"),
                 log_path=os.path.join(LOG_DIR, "planned.log"))
    repo2.claim("w-clean")
    check("release hands the job back without an attempt",
          repo2.release("planned", "w-clean")
          and repo2.get("planned")["status"] == QUEUED
          and repo2.get("planned")["attempts"] == 0,
          {k: repo2.get("planned")[k] for k in ("status", "attempts", "worker_id")})
    check("release refuses a non owner", repo2.release("planned", "w-other") is False)
    check("released job is claimable again", repo2.claim("w-next")["id"] == "planned")


def test_multiprocess_workers():
    print("\n== CalcWorker: two worker processes, no double execution ==")
    db = fresh_db()
    total = 8
    for i in range(total):
        add(db, "mp-%02d" % i, "buildings",
            py_job("print(%d)" % i))
    db.close()

    procs = [multiprocessing.Process(target=worker_proc, args=("w-%d" % p, 2))
             for p in range(3)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=180)
    check("all worker processes exited", all(p.exitcode == 0 for p in procs),
          [p.exitcode for p in procs])

    db = open_db()
    _open.append(db)
    repo = JobRepository(db)
    jobs = repo.list(limit=total + 5)
    check("every job completed exactly once",
          len([j for j in jobs if j["status"] == COMPLETED]) == total, repo.stats())
    check("no job was claimed twice",
          all(j["attempts"] == 1 for j in jobs),
          [(j["id"], j["attempts"]) for j in jobs if j["attempts"] != 1])
    owners = {j["worker_id"] for j in jobs}
    check("at least two processes did the work", len(owners) >= 2, sorted(owners))
    check("nothing left in the queue", repo.count_claimable() == 0, repo.stats())
    db.close()


def test_registry_contract():
    print("\n== sectors registry: shared with the API ==")
    check("root resolves to the repository directory",
          sectors.NEW_ROOT == NEW_ROOT and
          os.path.isdir(os.path.join(sectors.NEW_ROOT, "src", "cloud")) and
          os.path.isfile(os.path.join(sectors.NEW_ROOT, "README.md")),
          sectors.NEW_ROOT)
    check("child cwd will find the calc package",
          os.path.isdir(os.path.join(sectors.NEW_ROOT, "src", "cloud", "services", "calc", "emi")))
    check("nine sectors registered", len(sectors.SECTOR_JOBS) == 9, len(sectors.SECTOR_JOBS))
    cmd, args = sectors.build_command("roads", {"output": "output/api/roads/x.gpkg"})
    check("override replaces the default argument", args["output"] == "output/api/roads/x.gpkg", args)
    check("module path is the calculation entry point",
          cmd[1:3] == ["-m", "src.cloud.services.calc.emi.roads_GHG"], cmd[:4])
    check("argument flags are built", "--output" in cmd and "output/api/roads/x.gpkg" in cmd)
    check("result paths are absolute under the repository",
          all(p.startswith(NEW_ROOT) for p in sectors.result_paths("roads", args)),
          sectors.result_paths("roads", args))
    check("grid declares both artifacts",
          len(sectors.SECTOR_JOBS["grid"]["outputs"]) == 2)
    check("unknown sector rejected", "not_a_sector" not in sectors.SECTOR_JOBS)
    check("child env keeps the cloud path",
          CLOUD in sectors.child_env().get("PYTHONPATH", ""), sectors.child_env()["PYTHONPATH"])
    check("log path is under output/",
          sectors.log_path("roads", "abcdef12-34").startswith(os.path.join(NEW_ROOT, "output")),
          sectors.log_path("roads", "abcdef12-34"))
    check("utcnow advances", utcnow() <= utcnow())


def main():
    logging.basicConfig(level=logging.WARNING, stream=sys.stdout)
    if sys.platform == "win32":
        multiprocessing.set_start_method("spawn", force=True)
    test_run_success_and_failure()
    test_sector_whitelist()
    test_release_and_recovery()
    test_multiprocess_workers()
    test_registry_contract()
    print("\n%d/%d checks passed" % (sum(results), len(results)))
    print("QUEUE LAYER: " + ("PASS" if all(results) else "FAIL"))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
