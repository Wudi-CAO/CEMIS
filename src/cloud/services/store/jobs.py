#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Calculation job repository with lease based claiming.

The queue semantics live entirely in the database, which is what makes the CaaS
service safe under multiple API processes and multiple worker processes:

* a worker takes a job with one guarded UPDATE, so two workers can never own it
* ownership carries a deadline (``lease_expires_at``) that the worker extends by
  heartbeating; a crashed worker stops extending it
* an expired lease becomes claimable again while ``attempts`` is below
  ``max_attempts``, otherwise the job is failed instead of looping forever
* finishing requires the same ``worker_id`` that claimed the row, so a stale
  worker that woke up late cannot overwrite the outcome of a retry
"""

import logging

from db import get_db, utcnow, plus_seconds, json_dump, json_load, config_value

logger = logging.getLogger(__name__)

QUEUED = "queued"
RUNNING = "running"
COMPLETED = "completed"
FAILED = "failed"
CANCELLED = "cancelled"

_TERMINAL = (COMPLETED, FAILED, CANCELLED)

#: status words accepted on the client reported task channel, mapped onto the
#: queue vocabulary so that /task/<id> answers the same values for every job
_REPORT_STATUSES = {
    "submitted": "submitted",
    "queued": QUEUED,
    "in progress": RUNNING,
    "in_progress": RUNNING,
    "running": RUNNING,
    "completed": COMPLETED,
    "failed": FAILED,
    "cancelled": CANCELLED,
}

_FIELDS = ("id", "sector", "module", "status", "priority", "params", "command",
           "result_paths", "log_path", "tail_log", "error", "attempts",
           "max_attempts", "exit_code", "worker_id", "lease_expires_at",
           "heartbeat_at", "created_at", "started_at", "finished_at")

_JSON_FIELDS = ("params", "command", "result_paths")


class JobRepository:
    #: how many times to retry claiming when another worker wins the race
    CLAIM_RACE_RETRIES = 5

    def __init__(self, db=None, lease_seconds=None, max_attempts=None):
        """
        Args:
            db: Database handle, defaults to the configured store
            lease_seconds (int, optional): ownership deadline granted on a claim,
                ``config.JOB_LEASE_SECONDS`` when omitted
            max_attempts (int, optional): claims a job gets before it is failed,
                ``config.JOB_MAX_ATTEMPTS`` when omitted
        """
        self.db = db or get_db()
        self.lease_seconds = int(lease_seconds or config_value("JOB_LEASE_SECONDS", 900))
        self.max_attempts = int(max_attempts or config_value("JOB_MAX_ATTEMPTS", 2))

    # -- row mapping --------------------------------------------------------
    def _to_dict(self, row):
        if not row:
            return None
        job = {name: row.get(name) for name in _FIELDS}
        for name in _JSON_FIELDS:
            job[name] = json_load(job.get(name), [] if name == "result_paths" else {})
        return job

    def _claimable(self, now):
        """A queued job, or a running job whose lease has expired."""
        return ("(status = ? OR (status = ? AND lease_expires_at IS NOT NULL"
                " AND lease_expires_at < ?))", [QUEUED, RUNNING, now])

    # -- create and read ----------------------------------------------------
    def create(self, job_id, sector, module, params=None, command=None,
               result_paths=None, log_path="", priority=100, max_attempts=None,
               status=QUEUED, tail_log=None, error=None, exit_code=None,
               started_at=None, finished_at=None, worker_id=None):
        """Insert one job row.

        The optional terminal columns exist so that reported and mocked jobs land
        in the same table as queued ones, which is what keeps a single read path
        for clients regardless of how a job was produced.
        """
        now = utcnow()
        row = {
            "id": job_id,
            "sector": sector,
            "module": module,
            "status": status,
            "priority": int(priority),
            "params": json_dump(params or {}),
            "command": json_dump(command or []),
            "result_paths": json_dump(result_paths or []),
            "log_path": log_path,
            "attempts": 0,
            "max_attempts": int(max_attempts or self.max_attempts),
            "created_at": now,
        }
        if tail_log is not None:
            row["tail_log"] = tail_log
        if error is not None:
            row["error"] = error
        if exit_code is not None:
            row["exit_code"] = int(exit_code)
        if worker_id:
            row["worker_id"] = worker_id
        if started_at:
            row["started_at"] = started_at
        if finished_at:
            row["finished_at"] = finished_at
        self.db.execute(
            "INSERT INTO jobs (%s) VALUES (%s)"
            % (", ".join(row.keys()), ", ".join(["?"] * len(row))), tuple(row.values()))
        return self.get(job_id)

    def get(self, job_id):
        return self._to_dict(self.db.query_one(
            "SELECT %s FROM jobs WHERE id = ?" % ", ".join(_FIELDS), (job_id,)))

    def list(self, status=None, sector=None, limit=50, offset=0):
        where, params = [], []
        if status:
            where.append("status = ?")
            params.append(status)
        if sector:
            where.append("sector = ?")
            params.append(sector)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        sql = "SELECT %s FROM jobs%s ORDER BY created_at DESC LIMIT ? OFFSET ?" % (
            ", ".join(_FIELDS), clause)
        params.extend([int(limit), int(offset or 0)])
        return [self._to_dict(r) for r in self.db.query(sql, params)]

    def stats(self):
        rows = self.db.query("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status")
        counts = {row["status"]: row["n"] for row in rows}
        return {"total": sum(counts.values()), **counts}

    def count_claimable(self, sectors=None):
        """Jobs a worker could still take, honouring an optional sector whitelist.

        Used by a draining worker to decide whether it may exit: the plain queue
        length would keep a sector restricted worker alive for jobs it never runs.
        """
        now = utcnow()
        condition, params = self._claimable(now)
        sql = "SELECT COUNT(*) AS n FROM jobs WHERE %s" % condition
        if sectors:
            sql += " AND sector IN (%s)" % ", ".join(["?"] * len(sectors))
            params = params + list(sectors)
        return int(self.db.scalar(sql, params, default=0) or 0)

    def report(self, job_id, status, result=None, sector="task", module="client report"):
        """Store a status announced by an external worker for one job id.

        The legacy RabbitMQ workers only know a job id, so an unknown id gets a
        row instead of losing the report. The reported text shares the ``tail_log``
        column: a job is either executed by a CaaS worker, which writes the
        process log there, or reported from outside, never both.

        Returns:
            dict: the stored row
        """
        mapped = _REPORT_STATUSES.get(str(status or "").strip().lower(), "submitted")
        now = utcnow()
        affected = self.db.execute(
            "UPDATE jobs SET status = ?, tail_log = ?," \
            " finished_at = CASE WHEN ? = ? THEN COALESCE(finished_at, ?) ELSE finished_at END"
            " WHERE id = ?",
            (mapped, result, mapped, COMPLETED, now, job_id))
        if not affected:
            self.create(job_id, sector, module, status=mapped, tail_log=result,
                        finished_at=now if mapped in _TERMINAL else None)
        return self.get(job_id)

    def record_completed(self, job_id, sector, module, params=None, tail_log=""):
        """Insert an instantly finished row, for mocked calculations.

        A mock must still be visible through ``GET /task/<id>`` exactly like a real
        job, which is only true if it lives in the same table.
        """
        now = utcnow()
        return self.create(job_id, sector, module, params=params, tail_log=tail_log,
                           status=COMPLETED, exit_code=0, started_at=now, finished_at=now)

    # -- claiming -----------------------------------------------------------
    def claim(self, worker_id, sectors=None, lease_seconds=None):
        """Take ownership of one job, or return None when nothing is free.

        Args:
            worker_id (str): identity of the calling worker
            sectors (Optional[list]): restrict claiming to these sector names
            lease_seconds (int, optional): ownership duration, defaults to config

        Returns:
            Optional[dict]: the claimed job row
        """
        lease = int(lease_seconds or self.lease_seconds)
        for _ in range(self.CLAIM_RACE_RETRIES):
            now = utcnow()
            candidate = self._pick_candidate(now, sectors)
            if not candidate:
                return None
            job_id = candidate["id"]
            condition, condition_params = self._claimable(now)

            # The guard repeats the selection condition, so a concurrent worker
            # that took the row first simply makes this statement affect 0 rows.
            affected = self.db.execute(
                "UPDATE jobs SET status = ?, worker_id = ?, lease_expires_at = ?,"
                " heartbeat_at = ?, started_at = COALESCE(started_at, ?),"
                " attempts = attempts + 1 WHERE id = ? AND %s" % condition,
                (RUNNING, worker_id, plus_seconds(lease, now), now, now, job_id)
                + tuple(condition_params))
            if affected:
                logger.info("Claimed job %s (%s) for worker %s", job_id,
                            candidate.get("sector"), worker_id)
                return self.get(job_id)
        return None

    def _pick_candidate(self, now, sectors=None):
        condition, params = self._claimable(now)
        sql = "SELECT id, sector FROM jobs WHERE %s" % condition
        if sectors:
            sql += " AND sector IN (%s)" % ", ".join(["?"] * len(sectors))
            params = params + list(sectors)
        sql += " ORDER BY priority DESC, created_at LIMIT 1"
        if self.db.supports_skip_locked:
            # MySQL 8: lock the row and walk past rows another worker holds,
            # which avoids serialising every claim on the same candidate.
            with self.db.transaction():
                return self.db.query_one(sql + " FOR UPDATE SKIP LOCKED", params)
        return self.db.query_one(sql, params)

    def heartbeat(self, job_id, worker_id, lease_seconds=None):
        """Extend the lease of a job this worker owns. False when it no longer does."""
        lease = int(lease_seconds or self.lease_seconds)
        now = utcnow()
        affected = self.db.execute(
            "UPDATE jobs SET lease_expires_at = ?, heartbeat_at = ?"
            " WHERE id = ? AND worker_id = ? AND status = ?",
            (plus_seconds(lease, now), now, job_id, worker_id, RUNNING))
        return affected > 0

    def release(self, job_id, worker_id, reason="worker shutdown"):
        """Hand an owned job back to the queue without consuming an attempt.

        Used on a planned worker shutdown: the child process is terminated before
        it produced anything, so failing the job would punish a retry that the
        restart was supposed to enable. The owner guard keeps a worker that lost
        its lease from pulling a job back out of another worker's hands.
        """
        return self.db.execute(
            "UPDATE jobs SET status = ?, worker_id = NULL, lease_expires_at = NULL,"
            " heartbeat_at = NULL, started_at = NULL, error = ?, attempts = attempts - 1"
            " WHERE id = ? AND worker_id = ? AND status = ? AND attempts > 0",
            (QUEUED, reason, job_id, worker_id, RUNNING)) > 0

    def requeue_expired(self):
        """Recover jobs whose owners stopped heartbeating.

        Returns:
            dict: job ids moved back to the queue and ids marked as failed
        """
        now = utcnow()
        expired = self.db.query(
            "SELECT id, attempts, max_attempts FROM jobs"
            " WHERE status = ? AND lease_expires_at IS NOT NULL AND lease_expires_at < ?",
            (RUNNING, now))
        requeued, failed = [], []
        for row in expired:
            exhausted = int(row["attempts"] or 0) >= int(row["max_attempts"] or 1)
            if exhausted:
                affected = self.db.execute(
                    "UPDATE jobs SET status = ?, worker_id = NULL, lease_expires_at = NULL,"
                    " error = ?, finished_at = ? WHERE id = ? AND status = ?",
                    (FAILED, "worker lease expired after %s attempts" % row["attempts"],
                     now, row["id"], RUNNING))
                if affected:
                    failed.append(row["id"])
            else:
                affected = self.db.execute(
                    "UPDATE jobs SET status = ?, worker_id = NULL, lease_expires_at = NULL"
                    " WHERE id = ? AND status = ?",
                    (QUEUED, row["id"], RUNNING))
                if affected:
                    requeued.append(row["id"])
        if requeued or failed:
            logger.warning("Recovered stale jobs: requeued=%s failed=%s", requeued, failed)
        return {"requeued": requeued, "failed": failed}

    # -- completion ---------------------------------------------------------
    def finish(self, job_id, worker_id, status, exit_code=None, result_paths=None,
               tail_log=None, error=None):
        """Record the outcome; only the owning worker may write it."""
        if status not in _TERMINAL:
            raise ValueError("finish() requires a terminal status, got %s" % status)
        fields = ["status = ?", "finished_at = ?", "worker_id = ?"]
        params = [status, utcnow(), worker_id]
        if exit_code is not None:
            fields.append("exit_code = ?")
            params.append(int(exit_code))
        if result_paths is not None:
            fields.append("result_paths = ?")
            params.append(json_dump(result_paths))
        if tail_log is not None:
            fields.append("tail_log = ?")
            params.append(tail_log)
        if error is not None:
            fields.append("error = ?")
            params.append(error)
        params.extend([job_id, worker_id, RUNNING])
        affected = self.db.execute(
            "UPDATE jobs SET %s WHERE id = ? AND worker_id = ? AND status = ?"
            % ", ".join(fields), params)
        return affected > 0

    def cancel(self, job_id):
        """Cancel a queued job. Running jobs are left to their worker."""
        return self.db.execute(
            "UPDATE jobs SET status = ?, finished_at = ?, error = ?"
            " WHERE id = ? AND status = ?",
            (CANCELLED, utcnow(), "cancelled by client", job_id, QUEUED)) > 0

    def retry(self, job_id):
        """Put a terminal job back into the queue with a fresh attempt budget."""
        job = self.get(job_id)
        if not job or job["status"] not in _TERMINAL:
            return False
        return self.db.execute(
            "UPDATE jobs SET status = ?, worker_id = NULL, lease_expires_at = NULL,"
            " heartbeat_at = NULL, started_at = NULL, finished_at = NULL, exit_code = NULL,"
            " error = NULL, tail_log = NULL, attempts = 0 WHERE id = ?",
            (QUEUED, job_id)) > 0
