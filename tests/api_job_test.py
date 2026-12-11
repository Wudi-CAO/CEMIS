"""Verify the CaaS API is stateless: enqueue through HTTP, execute in a worker,
read back from a second process."""
import json
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_ROOT = os.path.abspath(os.path.join(HERE, ".."))
CLOUD = os.path.join(NEW_ROOT, "src", "cloud")
sys.path.insert(0, CLOUD)

from db import get_db                                        # noqa: E402
from services.calc import sectors                            # noqa: E402
from services.queue import CalcWorker                        # noqa: E402
from services.store import JobRepository, COMPLETED, QUEUED, CANCELLED  # noqa: E402

results = []
PREFIX = "/api/computing"


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  | " + str(detail) if detail else ""))


def make_app():
    from webapi import create_app
    return create_app().test_client()


def read_task_in_other_process(task_id, out_queue):
    """Runs in a separate interpreter: proves the status is not process local."""
    sys.path.insert(0, CLOUD)
    from db import get_db
    from services.store import JobRepository
    job = JobRepository(get_db()).get(task_id)
    out_queue.put(job and {"status": job["status"], "exit_code": job["exit_code"]})


def test_registry_and_submit():
    print("\n== CaaS API: registry and submission ==")
    client = make_app()

    resp = client.get(PREFIX + "/calc/sectors")
    body = resp.get_json()
    check("GET /calc/sectors ok", resp.status_code == 200 and body["status"] == "success")
    check("nine sectors exposed to the SDK", len(body["sectors"]) == 9, len(body["sectors"]))
    check("sector defaults preserved",
          body["sectors"]["roads"]["default_args"]["input-dir"] == "data/beijing2021_roads",
          body["sectors"]["roads"]["default_args"])

    resp = client.post(PREFIX + "/calc/not_a_sector", json={})
    check("unknown sector rejected with 404", resp.status_code == 404, resp.get_json()["supported"])

    repo = JobRepository(get_db())
    total_before = repo.stats()["total"]

    resp = client.post(PREFIX + "/calc/power", json={"params": {"output": "output/api/power/apitest.csv"}})
    body = resp.get_json()
    check("POST /calc/power returns a task id", resp.status_code == 200 and body.get("task_id"),
          body.get("task_id"))
    check("submitted job reports queued, not fake running",
          body.get("job_status") == QUEUED, body.get("job_status"))
    task_id = body["task_id"]

    job = JobRepository(get_db()).get(task_id)
    check("job row written to the shared store", job is not None)
    check("command stored with the job",
          job["command"][:2] == [sys.executable, "-m"]
          and job["command"][2].endswith("power_GHG"), job["command"][2:])
    check("override reached the stored arguments",
          job["params"]["output"] == "output/api/power/apitest.csv", job["params"])
    check("log path and artifacts prepared",
          job["log_path"].endswith(".log") and job["result_paths"]
          and job["result_paths"][0].endswith("apitest.csv"), job["result_paths"])

    resp = client.get(PREFIX + "/task/" + task_id)
    body = resp.get_json()["task"]
    check("GET /task/<id> reads the queue row",
          body["status"] == QUEUED and body["attempts"] == 0, body["status"])
    check("log path is not leaked to clients", "log_path" not in body, sorted(body.keys()))

    resp = client.post(PREFIX + "/calc/power", json={"id": task_id})
    check("resubmitting the same id is idempotent",
          resp.get_json().get("deduplicated") is True
          and repo.stats()["total"] == total_before + 1, resp.get_json())
    return task_id


def test_report_and_mock_channels():
    print("\n== CaaS API: legacy report channel and mocks ==")
    client = make_app()
    repo = JobRepository(get_db())
    external = "legacy-" + os.urandom(3).hex()

    resp = client.put(PREFIX + "/task", data=json.dumps({
        "id": external, "Execution Status": "In Progress"}),
        content_type="application/json")
    check("legacy PUT /computing/task accepted", resp.status_code == 200, resp.get_json())
    check("reported status persisted",
          repo.get(external)["status"] == "running", repo.get(external)["status"])

    resp = client.put(PREFIX + "/task", data=json.dumps({
        "id": external, "Execution Status": "Completed",
        "Execution Result": "Road result file written to x.gpkg"}),
        content_type="application/json")
    job = repo.get(external)
    check("completion reported in Chinese-free payload",
          job["status"] == COMPLETED and "x.gpkg" in job["tail_log"], job["status"])
    check("finished_at set by the report", job["finished_at"] is not None)

    resp = client.post(PREFIX + "/task", data=json.dumps({
        "id": external + "-cn", "执行状态": "已完成", "执行结果": "ok"}),
        content_type="application/json")
    check("unknown status words stay readable",
          resp.status_code == 200 and repo.get(external + "-cn")["status"] == "submitted",
          repo.get(external + "-cn")["status"])

    resp = client.post(PREFIX + "/moves/run", json={"scenario_id": "s-1"})
    moves_id = resp.get_json()["task_id"]
    check("mock MOVES returns completed", resp.get_json()["status"] == "completed")
    check("mock job is queryable like a real one",
          repo.get(moves_id)["status"] == COMPLETED and repo.get(moves_id)["exit_code"] == 0,
          repo.get(moves_id)["status"])

    resp = client.post(PREFIX + "/moves/emission-factors", json={"scenario_id": "s-1", "x": 1})
    check("MOVES factors echo received inputs",
          resp.get_json()["inputs_received"] == ["x"], resp.get_json()["inputs_received"])

    resp = client.get(PREFIX + "/task/does-not-exist")
    check("unknown task still 404", resp.status_code == 404)
    return external


def test_queue_introspection(task_id, external):
    print("\n== CaaS API: queue introspection and lifecycle ==")
    client = make_app()
    repo = JobRepository(get_db())

    resp = client.get(PREFIX + "/calc/jobs?sector=power&limit=5")
    body = resp.get_json()
    check("job list filters by sector",
          all(job["sector"] == "power" for job in body["jobs"]) and body["counts"]["total"] > 0,
          [job["sector"] for job in body["jobs"]])
    check("requested job appears in the list",
          any(job["id"] == task_id for job in body["jobs"]), body["jobs"])

    resp = client.get(PREFIX + "/queue/stats")
    body = resp.get_json()
    check("queue stats expose depth and claimable",
          {"queued", "running", "claimable", "counts", "workers"} <= set(body.keys()), body)

    resp = client.get(PREFIX + "/calc/workers")
    check("worker listing responds", resp.status_code == 200
          and isinstance(resp.get_json()["workers"], list))

    resp = client.post(PREFIX + "/calc/reap")
    check("manual reap endpoint works",
          set(resp.get_json()) >= {"requeued", "failed"}, resp.get_json())

    other = "cancel-me-" + os.urandom(3).hex()
    repo.create(other, "roads", "roads_GHG", command=[sys.executable, "-c", "print(1)"])
    resp = client.post(PREFIX + "/task/" + other + "/cancel")
    check("queued job can be cancelled",
          resp.get_json()["cancelled"] is True and repo.get(other)["status"] == CANCELLED,
          repo.get(other)["status"])
    resp = client.post(PREFIX + "/task/" + other + "/cancel")
    check("cancelling twice changes nothing", resp.get_json()["cancelled"] is False)

    resp = client.post(PREFIX + "/task/" + other + "/retry")
    check("a terminal job can be requeued",
          resp.get_json()["retried"] is True and repo.get(other)["status"] == QUEUED)
    check("retry clears the attempt budget", repo.get(other)["attempts"] == 0)

    resp = client.post(PREFIX + "/task/" + task_id + "/retry")
    check("a queued job cannot be retried", resp.get_json()["retried"] is False,
          resp.get_json()["message"])

    resp = client.get(PREFIX + "/task/" + task_id + "/log")
    check("log endpoint answers without exposing paths",
          resp.status_code == 200 and "log_path" not in resp.get_json(),
          sorted(resp.get_json().keys()))


def test_execution_then_cross_process_read(task_id):
    print("\n== CaaS API: a worker executes what the API enqueued ==")
    marker = os.path.join(NEW_ROOT, "output", "api", "power", "apitest.csv")
    if os.path.exists(marker):
        os.remove(marker)

    worker = CalcWorker(db=get_db(), worker_id="apitest-w", concurrency=1,
                        poll_interval=0.2, heartbeat_seconds=1)
    worker.run(drain=True, max_jobs=1)

    job = JobRepository(get_db()).get(task_id)
    check("enqueued job completed in a worker process", job["status"] == COMPLETED,
          (job["status"], job["error"], job["exit_code"]))
    check("real emission table written", os.path.exists(marker), marker)
    check("artifact reported", job["result_paths"] == [marker], job["result_paths"])
    check("calculation output captured",
          "thermal power emissions" in (job["tail_log"] or ""), job["tail_log"])
    check("owner and attempt recorded",
          job["worker_id"] == "apitest-w" and job["attempts"] == 1,
          (job["worker_id"], job["attempts"]))

    queue = multiprocessing.Queue()
    proc = multiprocessing.Process(target=read_task_in_other_process, args=(task_id, queue))
    proc.start()
    seen = queue.get(timeout=60)
    proc.join(timeout=60)
    check("a second process reads the same job state",
          seen == {"status": COMPLETED, "exit_code": 0}, seen)


def main():
    import logging
    logging.basicConfig(level=logging.WARNING, stream=sys.stdout)
    if sys.platform == "win32":
        multiprocessing.set_start_method("spawn", force=True)
    get_db().init_schema()
    task_id = test_registry_and_submit()
    external = test_report_and_mock_channels()
    test_queue_introspection(task_id, external)
    test_execution_then_cross_process_read(task_id)
    print("\n%d/%d checks passed" % (sum(results), len(results)))
    print("CAAS API: " + ("PASS" if all(results) else "FAIL"))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
