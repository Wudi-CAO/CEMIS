#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Persistent stores for the CEMIS cloud services.

These repositories are the single source of truth for dataset metadata, CaaS
jobs and the mocked ledger, so any number of API processes and calculation
worker processes observe the same state.
"""

from .datasets import DatasetRepository
from .workers import WorkerRepository
from .jobs import (
    JobRepository,
    QUEUED,
    RUNNING,
    COMPLETED,
    FAILED,
    CANCELLED,
)
from .ledger import LedgerRepository, PENDING, COMMITTED

__all__ = [
    "DatasetRepository",
    "WorkerRepository",
    "JobRepository",
    "LedgerRepository",
    "QUEUED",
    "RUNNING",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "PENDING",
    "COMMITTED",
]
