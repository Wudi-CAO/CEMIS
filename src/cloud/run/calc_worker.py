#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Standalone CaaS calculation worker.

Start one process per CPU/core set that may run emission calculations::

    python src/cloud/run/calc_worker.py --concurrency 2
    python src/cloud/run/calc_worker.py --sectors grid,roads --drain

Jobs are taken from the shared database, so any number of these processes can run
on any number of hosts next to any number of API processes. ``calc_road_emi_worker.py``
is the legacy RabbitMQ driven worker and stays untouched; both drain the same
sector calculations, this one simply keeps the queue state in the database.
"""

import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_db                                   # noqa: E402
from services.queue import CalcWorker, install_signal_handlers  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CEMIS CaaS calculation worker")
    parser.add_argument("--worker-id", default="",
                        help="stable identity, generated from host and pid when empty")
    parser.add_argument("--concurrency", type=int, default=0,
                        help="simultaneous calculation processes")
    parser.add_argument("--sectors", default="",
                        help="comma separated sector whitelist, empty for all")
    parser.add_argument("--lease-seconds", type=int, default=0,
                        help="job ownership deadline, renewed by heartbeats")
    parser.add_argument("--poll-interval", type=float, default=0,
                        help="seconds an idle worker waits for a wakeup")
    parser.add_argument("--drain", action="store_true",
                        help="exit once the queue is empty instead of staying resident")
    parser.add_argument("--max-jobs", type=int, default=0,
                        help="exit after this many finished jobs")
    parser.add_argument("--idle-timeout", type=float, default=0,
                        help="exit after this many idle seconds")
    parser.add_argument("--log-level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    db = get_db()
    db.init_schema()

    worker = CalcWorker(
        worker_id=args.worker_id or None,
        db=db,
        concurrency=args.concurrency or None,
        sectors_filter=[s.strip() for s in args.sectors.split(",") if s.strip()] or None,
        lease_seconds=args.lease_seconds or None,
        poll_interval=args.poll_interval or None,
    )
    install_signal_handlers(worker)
    return worker.run(drain=args.drain, max_jobs=args.max_jobs,
                      idle_timeout=args.idle_timeout or None)


if __name__ == "__main__":
    main()
    sys.exit(0)
