#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Storage schema for the CEMIS cloud services.

The same logical schema is maintained for two backends on purpose:

* ``mysql``  - the production store (configured through ``config.DB_*``)
* ``sqlite`` - the mock store used by tests and local development

Keeping two DDL variants (instead of an ORM) lets the production statements use
MySQL features the job queue relies on, in particular ``FOR UPDATE SKIP LOCKED``
for concurrent workers, while the tests stay dependency-free.

Timestamps are stored as fixed-width, second-precision-free ISO-8601 UTC strings
(``YYYY-MM-DDTHH:MM:SS.ffffff``). Lexicographic order of that format equals
chronological order, so both backends can sort and compare with plain string
semantics and no driver specific datetime handling.
"""

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Column definitions shared by both backends: (name, mysql_type, sqlite_type)
# ---------------------------------------------------------------------------

_DATASETS_COLS = [
    ("name", "VARCHAR(200) NOT NULL", "TEXT NOT NULL"),
    ("description", "VARCHAR(1000) NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("data_type", "VARCHAR(32) NOT NULL DEFAULT 'file'", "TEXT NOT NULL DEFAULT 'file'"),
    ("path_or_table", "VARCHAR(500) NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("metadata", "TEXT", "TEXT"),
    ("created_at", "VARCHAR(32) NOT NULL", "TEXT NOT NULL"),
    ("updated_at", "VARCHAR(32) NOT NULL", "TEXT NOT NULL"),
]

_JOBS_COLS = [
    ("id", "VARCHAR(36) NOT NULL", "TEXT NOT NULL"),
    ("sector", "VARCHAR(64) NOT NULL", "TEXT NOT NULL"),
    ("module", "VARCHAR(128) NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("status", "VARCHAR(16) NOT NULL DEFAULT 'queued'", "TEXT NOT NULL DEFAULT 'queued'"),
    ("priority", "INT NOT NULL DEFAULT 100", "INTEGER NOT NULL DEFAULT 100"),
    ("params", "TEXT", "TEXT"),
    ("command", "TEXT", "TEXT"),
    ("result_paths", "TEXT", "TEXT"),
    ("log_path", "VARCHAR(500) NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("tail_log", "TEXT", "TEXT"),
    ("error", "TEXT", "TEXT"),
    ("attempts", "INT NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("max_attempts", "INT NOT NULL DEFAULT 1", "INTEGER NOT NULL DEFAULT 1"),
    ("exit_code", "INT", "INTEGER"),
    # Lease based claiming: a worker owns a job only until lease_expires_at.
    ("worker_id", "VARCHAR(128)", "TEXT"),
    ("lease_expires_at", "VARCHAR(32)", "TEXT"),
    ("heartbeat_at", "VARCHAR(32)", "TEXT"),
    ("created_at", "VARCHAR(32) NOT NULL", "TEXT NOT NULL"),
    ("started_at", "VARCHAR(32)", "TEXT"),
    ("finished_at", "VARCHAR(32)", "TEXT"),
]

_LEDGER_COLS = [
    ("seq", "BIGINT NOT NULL AUTO_INCREMENT", "INTEGER PRIMARY KEY AUTOINCREMENT"),
    ("tx_id", "VARCHAR(64) NOT NULL", "TEXT NOT NULL"),
    ("tx_type", "VARCHAR(128) NOT NULL DEFAULT 'unknown'", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("payload", "TEXT", "TEXT"),
    ("status", "VARCHAR(16) NOT NULL DEFAULT 'pending'", "TEXT NOT NULL DEFAULT 'pending'"),
    ("block_index", "INT", "INTEGER"),
    # Optional caller supplied key, used to make resubmits idempotent.
    ("idempotency_key", "VARCHAR(191)", "TEXT"),
    ("source", "VARCHAR(64) NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("created_at", "VARCHAR(32) NOT NULL", "TEXT NOT NULL"),
    ("committed_at", "VARCHAR(32)", "TEXT"),
]

_WORKERS_COLS = [
    ("worker_id", "VARCHAR(128) NOT NULL", "TEXT NOT NULL"),
    ("hostname", "VARCHAR(128) NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''"),
    ("pid", "INT", "INTEGER"),
    ("concurrency", "INT NOT NULL DEFAULT 1", "INTEGER NOT NULL DEFAULT 1"),
    ("status", "VARCHAR(16) NOT NULL DEFAULT 'idle'", "TEXT NOT NULL DEFAULT 'idle'"),
    ("current_jobs", "INT NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("processed", "INT NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("started_at", "VARCHAR(32) NOT NULL", "TEXT NOT NULL"),
    ("last_seen_at", "VARCHAR(32)", "TEXT"),
]

_SCHEMA_VERSION_COLS = [
    ("version", "INT NOT NULL", "INTEGER NOT NULL"),
    ("applied_at", "VARCHAR(32) NOT NULL", "TEXT NOT NULL"),
]

# table -> (columns, primary key columns, indexes)
_TABLES = {
    "datasets": (_DATASETS_COLS, ["name"], []),
    "jobs": (_JOBS_COLS, ["id"], [
        ("idx_jobs_claim", ["status", "priority", "created_at"]),
        ("idx_jobs_worker", ["worker_id", "status"]),
    ]),
    "ledger_transactions": (_LEDGER_COLS, ["seq"], [
        ("idx_ledger_tx_id", ["tx_id"]),
        ("idx_ledger_type", ["tx_type", "committed_at"]),
        ("idx_ledger_block", ["block_index"]),
        ("uq_ledger_idempotency", ["idempotency_key"]),
    ]),
    "workers": (_WORKERS_COLS, ["worker_id"], []),
    "schema_version": (_SCHEMA_VERSION_COLS, ["version"], []),
}

_MYSQL_TABLE_OPTIONS = "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"


def _create_table(table, backend):
    cols, pk, indexes = _TABLES[table]
    type_of = {name: (mysql_type if backend == "mysql" else sqlite_type)
               for name, mysql_type, sqlite_type in cols}
    lines = ["  %s %s" % (name, type_of[name]) for name, _mysql, _sqlite in cols]

    # A table whose key column already declares PRIMARY KEY inline (the ledger
    # auto increment sequence) must not declare a table level key as well.
    single_key = len(pk) == 1 and "PRIMARY KEY" in type_of[pk[0]].upper()
    if not single_key:
        lines.append("  PRIMARY KEY (%s)" % ", ".join(pk))

    if backend == "mysql":
        # MySQL has no IF NOT EXISTS for standalone index statements, so every
        # index is declared inline and the whole DDL stays idempotent.
        for name, columns in indexes:
            joined = ", ".join(columns)
            if name.startswith("uq_"):
                lines.append("  UNIQUE KEY %s (%s)" % (name, joined))
            else:
                lines.append("  KEY %s (%s)" % (name, joined))
        return "CREATE TABLE IF NOT EXISTS %s (\n%s\n) %s" % (
            table, ",\n".join(lines), _MYSQL_TABLE_OPTIONS)

    return "CREATE TABLE IF NOT EXISTS %s (\n%s\n)" % (table, ",\n".join(lines))


def statements(backend):
    """Return the ordered DDL statements for one backend."""
    if backend not in ("mysql", "sqlite"):
        raise ValueError("Unsupported storage backend: %s" % backend)

    stmts = [_create_table(table, backend) for table in _TABLES]

    if backend == "sqlite":
        for table, (_cols, _pk, indexes) in _TABLES.items():
            for name, index_cols in indexes:
                joined = ", ".join(index_cols)
                kind = "UNIQUE INDEX" if name.startswith("uq_") else "INDEX"
                stmts.append(
                    "CREATE %s IF NOT EXISTS %s ON %s (%s)" % (kind, name, table, joined))
    return stmts


def columns(table):
    """Column names of a logical table."""
    return [name for name, _mysql, _sqlite in _TABLES[table][0]]


def tables():
    """Logical table names, in creation order."""
    return list(_TABLES.keys())
