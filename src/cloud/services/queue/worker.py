#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Calculation worker loop: claim, execute, heartbeat, recover.

A worker holds no authoritative state. Every pass it

1. requeues jobs whose previous owners stopped heartbeating,
2. starts as many queued jobs as its concurrency allows, each one taken with a
   guarded UPDATE so no second worker can take it too,
3. extends the lease of the jobs it runs and drops the ones it no longer owns,
4. records the outcome of the child processes that finished.

Because ownership is a database row and not a process handle, any number of
workers can run on any number of machines against the same queue, and restarting
one neither loses jobs nor runs them twice.
"""

import logging
import os
import signal
import socket
import subprocess
import threading
import time
import uuid

from db import get_db, config_value as _setting
from services.calc import sectors
from services.store import (
    JobRepository,
    WorkerRepository,
    COMPLETED,
    FAILED,
)

from .notify import build_notifier

logger = logging.getLogger(__name__)


class CalcWorker:
    def __init__(self, worker_id=None, db=None, jobs=None, workers=None, notifier=None,
                 concurrency=None, sectors_filter=None, lease_seconds=None,
                 poll_interval=None, heartbeat_seconds=None, reap_seconds=None,
                 shutdown_grace=None):
        """
        Args:
            worker_id (str, optional): stable identity, generated when omitted
            concurrency (int, optional): simultaneous child processes, defaults to
                ``config.WORKER_CONCURRENCY``
            sectors_filter (Optional[list]): only claim these sectors, so that a
                GPU or storage bound calculation can be pinned to specific workers
        """
        self.db = db or get_db()
        self.lease_seconds = int(lease_seconds or _setting("JOB_LEASE_SECONDS", 900))
        self.jobs = jobs or JobRepository(self.db, lease_seconds=self.lease_seconds,
                                          max_attempts=_setting("JOB_MAX_ATTEMPTS", 2))
        self.workers = workers or WorkerRepository(self.db)
        self.notifier = notifier if notifier is not None else build_notifier()
        self.concurrency = max(1, int(concurrency or _setting("WORKER_CONCURRENCY", 1)))
        self.sectors_filter = list(sectors_filter) if sectors_filter else None
        self.poll_interval = float(poll_interval or _setting("JOB_POLL_INTERVAL", 2))
        self.heartbeat_seconds = float(heartbeat_seconds
                                       or _setting("WORKER_HEARTBEAT_SECONDS", 30))
        self.reap_seconds = float(reap_seconds or max(5.0, self.lease_seconds / 3.0))
        self.shutdown_grace = float(shutdown_grace if shutdown_grace is not None else 10)

        self.worker_id = worker_id or "%s-%d-%s" % (
            socket.gethostname(), os.getpid(), uuid.uuid4().hex[:4])
        self._children = {}
        self._stop = threading.Event()
        self.processed = 0
        self._reported = 0
        self._last_reap = 0.0
        self._last_heartbeat = 0.0

    # -- lifecycle ----------------------------------------------------------
    def stop(self, signum=None, frame=None):
        """Ask the loop to exit (also usable as a signal handler)."""
        self._stop.set()

    def run(self, drain=False, max_jobs=0, idle_timeout=None):
        """Serve the queue.

        Args:
            drain (bool): exit once the queue is empty instead of staying resident
            max_jobs (int): stop after this many finished jobs (0 for unlimited)
            idle_timeout (float, optional): exit after this many idle seconds
        """
        self.workers.register(self.worker_id, socket.gethostname(), os.getpid(),
                              self.concurrency)
        logger.info("Worker %s started (notifier=%s, concurrency=%d, lease=%ds)",
                    self.worker_id, self.notifier.name, self.concurrency, self.lease_seconds)
        idle_since = None
        try:
            while not self._stop.is_set():
                self._maybe_reap()
                busy = self._tick()
                if max_jobs and self.processed >= int(max_jobs):
                    break
                if drain and not busy and not self._pending_in_queue():
                    break
                if busy:
                    idle_since = None
                elif idle_timeout:
                    if idle_since is None:
                        idle_since = time.time()
                    elif time.time() - idle_since > float(idle_timeout):
                        logger.info("Worker %s idle for %ss, exiting",
                                    self.worker_id, idle_timeout)
                        break
                self._wait(busy)
        except KeyboardInterrupt:  # pragma: no cover - interactive
            logger.info("Worker %s interrupted", self.worker_id)
        finally:
            self._shutdown_children()
            self.workers.mark_stopped(self.worker_id)
            self.notifier.close()
        logger.info("Worker %s stopped after %d jobs", self.worker_id, self.processed)
        return self.processed

    def _wait(self, busy):
        """Sleep between passes, woken early by the notification channel."""
        if busy:
            time.sleep(min(self.poll_interval, 0.2))
            return
        self.notifier.wait(self.poll_interval)

    def _pending_in_queue(self):
        return self.jobs.count_claimable(self.sectors_filter) > 0

    def _maybe_reap(self):
        now = time.time()
        if now - self._last_reap >= self.reap_seconds:
            self._last_reap = now
            self.jobs.requeue_expired()

    # -- one scheduler pass -------------------------------------------------
    def _tick(self):
        self._collect_children()
        claimed = self._fill_slots()
        self._keep_leases()
        self._report()
        return bool(claimed or self._children)

    def _fill_slots(self):
        claimed = False
        while len(self._children) < self.concurrency and not self._stop.is_set():
            job = self.jobs.claim(self.worker_id, sectors=self.sectors_filter)
            if not job:
                break
            self._start(job)
            claimed = True
        return claimed

    def _start(self, job):
        """Spawn the calculation child process for a claimed job."""
        job_id = job["id"]
        sector = job["sector"]
        command = list(job.get("command") or [])
        if not command:
            if sector not in sectors.SECTOR_JOBS:
                self.jobs.finish(job_id, self.worker_id, FAILED,
                                 error="no command stored and unknown sector %s" % sector)
                return
            command, _args = sectors.build_command(sector, job.get("params"), job_id)

        log_path = job.get("log_path") or sectors.log_path(sector, job_id)
        try:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            handle = open(log_path, "w", encoding="utf-8")
        except OSError as e:
            self.jobs.finish(job_id, self.worker_id, FAILED, error="log file: %s" % e)
            return

        try:
            process = subprocess.Popen(command, cwd=sectors.NEW_ROOT,
                                       env=sectors.child_env(), stdout=handle,
                                       stderr=subprocess.STDOUT)
        except OSError as e:
            handle.close()
            self.jobs.finish(job_id, self.worker_id, FAILED,
                             error="failed to start: %s" % e, tail_log=str(e))
            return

        self._children[job_id] = {
            "process": process,
            "handle": handle,
            "log_path": log_path,
            "sector": sector,
            "result_paths": list(job.get("result_paths") or []),
        }
        logger.info("Worker %s started %s (%s)", self.worker_id, sector, job_id)

    def _collect_children(self):
        """Write down the outcome of every child process that has exited."""
        finished = 0
        for job_id, child in list(self._children.items()):
            exit_code = child["process"].poll()
            if exit_code is None:
                continue
            self._close_handle(child)
            tail = sectors.tail_log(child["log_path"])
            status = COMPLETED if exit_code == 0 else FAILED
            results = [path for path in child["result_paths"] if os.path.exists(path)]
            error = None
            if exit_code != 0:
                error = "exit code %s" % exit_code
                if tail:
                    error = "%s: %s" % (error, tail.strip()[-500:])
            if not self.jobs.finish(job_id, self.worker_id, status, exit_code=exit_code,
                                    result_paths=results, tail_log=tail, error=error):
                # The lease was revoked while the child ran, so another worker owns
                # the row now and its outcome must not be overwritten here.
                logger.warning("Worker %s lost ownership of %s, discarding its result",
                               self.worker_id, job_id)
            self._children.pop(job_id, None)
            finished += 1
        self.processed += finished
        return finished

    def _keep_leases(self):
        """Heartbeat the running jobs; stop children we no longer own."""
        if not self._children:
            return
        now = time.time()
        if now - self._last_heartbeat < self.heartbeat_seconds:
            return
        self._last_heartbeat = now
        for job_id in list(self._children.keys()):
            if self.jobs.heartbeat(job_id, self.worker_id):
                continue
            logger.warning("Worker %s no longer owns %s, terminating it",
                           self.worker_id, job_id)
            child = self._children.pop(job_id)
            self._terminate(child)
            self._close_handle(child)

    def _close_handle(self, child):
        try:
            child["handle"].close()
        except OSError:  # pragma: no cover
            pass

    def _terminate(self, child):
        process = child["process"]
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=self.shutdown_grace)
        except subprocess.TimeoutExpired:
            process.kill()

    def _shutdown_children(self):
        """Planned exit: stop children and put their jobs back for another worker."""
        for job_id in list(self._children.keys()):
            child = self._children[job_id]
            self._terminate(child)
            self._close_handle(child)
            if child["process"].poll() is None:  # pragma: no cover - kill ignored
                logger.error("Child of job %s survived shutdown, its lease will expire",
                             job_id)
                continue
            self.jobs.release(job_id, self.worker_id)
            self._children.pop(job_id, None)

    def _report(self):
        delta = self.processed - self._reported
        self._reported = self.processed
        self.workers.beat(self.worker_id, current_jobs=len(self._children),
                          status="busy" if self._children else "idle",
                          processed_delta=delta)


def install_signal_handlers(worker):
    """Translate SIGINT/SIGTERM into a graceful loop exit."""
    for name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, worker.stop)
            except (ValueError, OSError):  # pragma: no cover - not the main thread
                pass
