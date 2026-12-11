#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Worker registration table.

Only observability: job ownership and mutual exclusion are enforced by the job
leases (see services.store.jobs). The table answers "how many workers are
alive right now and how much did each process", which is otherwise impossible to
see once the state leaves a single process memory.
"""

from db import get_db, utcnow, plus_seconds


class WorkerRepository:
    def __init__(self, db=None):
        self.db = db or get_db()

    def register(self, worker_id, hostname="", pid=None, concurrency=1):
        """Insert or refresh the row of one worker."""
        now = utcnow()
        affected = self.db.execute(
            "UPDATE workers SET hostname = ?, pid = ?, concurrency = ?,"
            " last_seen_at = ?, status = ? WHERE worker_id = ?",
            (hostname, int(pid or 0), int(concurrency), now, "idle", worker_id))
        if affected:
            return True
        try:
            self.db.execute(
                "INSERT INTO workers (worker_id, hostname, pid, concurrency, status,"
                " current_jobs, processed, started_at, last_seen_at)"
                " VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?)",
                (worker_id, hostname, int(pid or 0), int(concurrency), "idle", now, now))
        except Exception:  # pragma: no cover - another process registered first
            self.db.execute(
                "UPDATE workers SET last_seen_at = ? WHERE worker_id = ?", (now, worker_id))
        return True

    def beat(self, worker_id, current_jobs=0, status="idle", processed_delta=0):
        """Report liveness, optionally crediting finished jobs."""
        now = utcnow()
        if processed_delta:
            return self.db.execute(
                "UPDATE workers SET last_seen_at = ?, current_jobs = ?, status = ?,"
                " processed = processed + ? WHERE worker_id = ?",
                (now, int(current_jobs), status, int(processed_delta), worker_id))
        return self.db.execute(
            "UPDATE workers SET last_seen_at = ?, current_jobs = ?, status = ?"
            " WHERE worker_id = ?",
            (now, int(current_jobs), status, worker_id))

    def mark_stopped(self, worker_id):
        return self.db.execute(
            "UPDATE workers SET status = ?, current_jobs = 0, last_seen_at = ?"
            " WHERE worker_id = ?", ("stopped", utcnow(), worker_id)) > 0

    def list(self, live_within=None):
        sql = ("SELECT worker_id, hostname, pid, concurrency, status, current_jobs,"
               " processed, started_at, last_seen_at FROM workers")
        params = ()
        if live_within:
            sql += " WHERE last_seen_at IS NOT NULL AND last_seen_at > ?"
            params = (plus_seconds(-abs(float(live_within))),)
        return self.db.query(sql + " ORDER BY started_at", params)

    def prune_stale(self, seconds):
        """Drop rows of workers that stopped reporting, keeping the table bounded."""
        cutoff = plus_seconds(-abs(float(seconds)))
        return self.db.execute(
            "DELETE FROM workers WHERE (last_seen_at IS NOT NULL AND last_seen_at < ?)"
            " OR last_seen_at IS NULL", (cutoff,))
