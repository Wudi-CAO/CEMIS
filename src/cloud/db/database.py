#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Backend agnostic SQL access layer.

Applications are written against one placeholder style (``?``) and one set of
helpers; the layer adapts them to MySQL (production, ``mysql-connector-python``)
or SQLite (tests and local development, standard library).

Two properties matter for the multi worker deployment this store is designed for:

* connections are thread local, so Flask worker threads and background threads
  never share a driver connection
* SQLite runs in WAL mode with a busy timeout, so several API processes and
  several calculation workers can share one mock database file during tests
"""

import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from . import schema

logger = logging.getLogger(__name__)

TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%f"

#: seconds a SQLite connection waits for another process to release the file
BUSY_SECONDS = 30.0


def is_busy_error(error):
    """True for a transient "another process is writing" SQLite failure."""
    text = str(error).lower()
    return "database is locked" in text or "database is busy" in text


def found_rows_flags():
    """Driver default client flags plus ``FOUND_ROWS``, or None when unavailable.

    MySQL and MariaDB report how many rows an ``UPDATE`` actually *changed*, while
    SQLite counts the rows it *matched*. The queue depends on the matched count: a
    heartbeat that rewrites a timestamp the clock has not advanced past still has to
    prove that the caller owns the row, otherwise a healthy child process gets
    terminated for lack of ownership. The flag goes into the handshake, so it has to
    be passed at connect time on top of the flags the driver would send anyway.
    """
    try:
        from mysql.connector.constants import ClientFlag
        return int(ClientFlag.get_default()) | int(ClientFlag.FOUND_ROWS)
    except Exception:  # pragma: no cover - depends on the installed driver
        return None


def utcnow():
    """Fixed width UTC timestamp string; lexicographic order == chronological."""
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def parse_time(value):
    return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=timezone.utc)


def plus_seconds(seconds, base=None):
    """Fixed width timestamp ``seconds`` after ``base`` (default: now, UTC).

    Lease deadlines are computed in Python rather than with SQL date functions
    so that MySQL and SQLite compare identical string values.
    """
    start = parse_time(base) if base else datetime.now(timezone.utc)
    return (start + timedelta(seconds=float(seconds))).strftime(TIME_FORMAT)


def version_tuple(text):
    """Highest ``x.y.z`` triple inside a server version string.

    MariaDB prepends a compatibility prefix (``5.5.5-10.11.5-MariaDB``) to keep
    old clients happy, so the meaningful release is the largest triple rather
    than the first one.
    """
    triples = [tuple(int(part) for part in found.split("."))
               for found in re.findall(r"\d+(?:\.\d+)+", text or "")]
    return max(triples) if triples else (0, 0, 0)


def json_dump(value):
    """Serialize a Python object for a TEXT column, None stays NULL."""
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, default=str)


def json_load(value, default=None):
    if value in (None, ""):
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        logger.warning("Corrupted JSON payload in storage, returning default")
        return default


def config_value(name, default=None):
    """Read one setting from the cloud config module.

    The store is imported from several entry points (API server, worker, tools),
    not all of which put the cloud directory on ``sys.path``. Missing configuration
    therefore falls back to the code default instead of failing the import.
    """
    try:
        import config
    except ImportError:  # pragma: no cover - depends on sys.path
        return default
    value = getattr(config, name, default)
    return default if value in (None, "") else value


def _adapt_for_mysql(sql, has_params):
    """Translate the portable ``?`` style into ``%s`` for MySQL.

    Literal percent signs must be doubled when the driver performs parameter
    interpolation, and neither conversion may touch text inside string
    literals, so the statement is scanned while tracking quoting.
    """
    out = []
    i = 0
    quote = None
    length = len(sql)
    while i < length:
        ch = sql[i]
        if quote:
            out.append(ch)
            if ch == quote:
                if i + 1 < length and sql[i + 1] == quote:  # doubled quote escape
                    out.append(sql[i + 1])
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "?":
            out.append("%s")
        elif ch == "%" and has_params:
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class Database:
    """Minimal dialect aware connection wrapper shared by all repositories."""

    def __init__(self, backend=None, sqlite_path=None, mysql=None):
        """
        Args:
            backend (str): 'mysql' or 'sqlite'; resolved from config when omitted
            sqlite_path (str): database file for the sqlite backend
            mysql (dict): connection arguments for the mysql backend
        """
        self.backend = backend or self._resolve_backend()
        if self.backend not in ("mysql", "sqlite"):
            raise ValueError("Unsupported storage backend: %s" % self.backend)

        self.sqlite_path = sqlite_path
        self.mysql = dict(mysql or {})
        self._local = threading.local()
        #: thread ident -> connection opened on its behalf, kept so that a
        #: finished thread stops occupying a connection slot on the server
        self._all_connections = {}
        self._lock = threading.Lock()
        self._tx_depth = 0
        self._server_version = None
        self._skip_locked = None
        self._pure_python = bool(self.mysql.get("use_pure"))

        if self.backend == "sqlite":
            if not self.sqlite_path:
                raise ValueError("sqlite backend requires sqlite_path")
            parent = os.path.dirname(os.path.abspath(self.sqlite_path))
            if parent:
                os.makedirs(parent, exist_ok=True)

    # -- configuration ------------------------------------------------------
    @staticmethod
    def _resolve_backend():
        try:
            import config
        except ImportError:  # pragma: no cover - depends on sys.path layout
            return "sqlite"
        explicit = getattr(config, "DB_BACKEND", "")
        if explicit:
            return explicit
        return "mysql" if getattr(config, "DB_HOST", "") else "sqlite"

    @classmethod
    def from_config(cls, sqlite_path=None):
        """Build the store described by the cloud configuration.

        Every entry point (API server, worker, migration script, test harness) has
        to reach the same database with the same driver workarounds, otherwise a
        server that needs ``auth_plugin`` pinned would work for one process and not
        for the next. ``sqlite_path`` overrides the configured file so that tests can
        keep their own store while still using this factory.
        """
        backend = cls._resolve_backend()
        if backend == "mysql":
            return cls("mysql", mysql={
                "host": str(config_value("DB_HOST", "")),
                "port": int(config_value("DB_PORT", 3306)),
                "user": str(config_value("DB_USER", "")),
                "password": str(config_value("DB_PASSWORD", "")),
                "database": str(config_value("DB_NAME", "")),
                "auth_plugin": str(config_value("DB_AUTH_PLUGIN", "")),
                "use_pure": bool(config_value("DB_USE_PURE", False)),
            })
        return cls("sqlite", sqlite_path=sqlite_path or
                   str(config_value("DB_SQLITE_PATH", "cemis_store.db")))

    @property
    def supports_skip_locked(self):
        """Whether ``FOR UPDATE SKIP LOCKED`` can be issued on this server.

        The queue uses it on MySQL 8+ to walk past rows another worker leases, and
        falls back to a single conditional UPDATE elsewhere, so getting this wrong
        in the pessimistic direction only costs a little throughput while getting it
        wrong the other way breaks the first claim with a syntax error.
        """
        if self.backend != "mysql":
            return False
        if self._skip_locked is None:
            probed = self._probe_skip_locked()
            self._skip_locked = self._version_allows_skip_locked() if probed is None else probed
            logger.info("FOR UPDATE SKIP LOCKED %s on %s",
                        "available" if self._skip_locked else "unsupported",
                        self.server_version() or "unknown server")
        return self._skip_locked

    def _version_allows_skip_locked(self):
        """Fallback rule: MySQL 8.0.1+, MariaDB 10.6+."""
        triple = version_tuple(self.server_version())
        if "mariadb" in self.server_version().lower():
            return triple >= (10, 6, 0)
        return triple >= (8, 0, 1)

    def _probe_skip_locked(self):
        """Ask the server by running the statement shape the claim uses.

        Version strings are unreliable here: MariaDB prepends a ``5.5.5-`` compat
        prefix to fool old clients and added ``SKIP LOCKED`` in its own 10.6. A
        syntax error is conclusive, a missing table is not, and any other failure
        (privileges, connection) still proves the parser accepted the clause.
        """
        try:
            self.query("SELECT id FROM jobs WHERE id = ? FOR UPDATE SKIP LOCKED",
                       ("__capability_probe__",))
            return True
        except Exception as e:
            text = str(e).lower()
            if "syntax" in text:
                return False
            if "exist" in text:
                return None
            return True

    def server_version(self):
        """Server release string, read once and cached (empty when unknown)."""
        if self._server_version is None:
            try:
                self._server_version = str(self.scalar("SELECT VERSION()") or "")
            except Exception as e:  # pragma: no cover - depends on the server
                logger.warning("Could not read the database server version: %s", e)
                self._server_version = ""
            logger.info("Storage backend %s, server version %s",
                        self.backend, self._server_version or "unknown")
        return self._server_version

    @property
    def is_mariadb(self):
        """True for a MariaDB server, which is addressed with the mysql backend."""
        return "mariadb" in self.server_version().lower()

    # -- connections --------------------------------------------------------
    def connect(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            return conn

        self._retire_finished_connections()

        if self.backend == "sqlite":
            import sqlite3
            conn = sqlite3.connect(self.sqlite_path, timeout=BUSY_SECONDS, isolation_level=None)
            conn.row_factory = sqlite3.Row
            # The busy timeout has to be installed before the first statement. Even
            # then SQLite refuses to wait for the exclusive lock a journal mode
            # change needs, so that statement is retried separately.
            conn.execute("PRAGMA busy_timeout=%d" % int(BUSY_SECONDS * 1000))
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._enable_wal(conn)
        else:
            import mysql.connector
            kwargs = dict(
                host=self.mysql.get("host"),
                port=int(self.mysql.get("port", 3306)),
                user=self.mysql.get("user"),
                password=self.mysql.get("password"),
                database=self.mysql.get("database"),
                charset="utf8mb4",
                autocommit=True,
            )
            # Local MariaDB builds on Windows negotiate auth plugins the connector
            # picks up on its own badly, and a server without TLS refuses the
            # default ssl_mode, so both have to be overridable.
            if self.mysql.get("auth_plugin"):
                kwargs["auth_plugin"] = self.mysql["auth_plugin"]
            if self.mysql.get("ssl_mode"):
                kwargs["ssl_mode"] = self.mysql["ssl_mode"]
            flags = found_rows_flags()
            if flags:
                kwargs["client_flags"] = flags
            if self._pure_python:
                kwargs["use_pure"] = True
            try:
                conn = mysql.connector.connect(**kwargs)
            except RuntimeError as e:
                # ``RuntimeError: Failed raising error`` is the C extension failing
                # to translate a server error into a driver exception. The pure
                # Python implementation reports the same condition usefully, so
                # switching drivers once turns an opaque crash into a real message.
                logger.warning("MySQL C extension could not connect (%s), "
                               "retrying with the pure Python driver", e)
                kwargs["use_pure"] = True
                self._pure_python = True
                conn = mysql.connector.connect(**kwargs)
            self._force_utf8mb4(conn)

        self._local.conn = conn
        with self._lock:
            self._all_connections[threading.get_ident()] = conn
        return conn

    def _retire_finished_connections(self):
        """Close connections left behind by threads that have ended.

        An HTTP server gives every request its own thread, so a thread local
        connection is not reused by the next request but created again, and a MySQL
        or MariaDB server refuses further connections once its slot limit is reached
        - after a few hundred requests, which looks like an outage rather than a
        leak. Threads that are still running keep their connection: taking one away
        mid query would turn a resource problem into a correctness one. The ceiling
        therefore only bounds how long a finished connection is held, and going over
        it is reported instead of enforced.
        """
        live = set(sys._current_frames())
        limit = int(config_value("DB_MAX_CONNECTIONS", 16) or 0)
        retired = 0
        with self._lock:
            for ident in [i for i in self._all_connections if i not in live]:
                self._close_quietly(self._all_connections.pop(ident))
                retired += 1
            # the connection the caller is about to open is not registered yet, +1
            if limit > 0 and len(self._all_connections) + 1 > limit:
                logger.warning("Keeping %d database connections for live threads "
                               "(DB_MAX_CONNECTIONS=%d); raise the limit or the "
                               "server's max_connections",
                               len(self._all_connections) + 1, limit)
        if retired:
            logger.debug("Retired %d database connection(s) of finished threads", retired)
        return self

    def _close_quietly(self, conn):
        """Close one connection, ignoring a driver that already lost it."""
        try:
            conn.close()
        except Exception:  # pragma: no cover - driver specific
            pass

    def _force_utf8mb4(self, conn):
        """Reassert the session charset after the server has overridden it.

        A server configured with ``init_connect='SET NAMES utf8'`` runs that
        statement for every account lacking the SUPER privilege, which silently
        replaces the utf8mb4 the driver negotiated in the handshake and makes every
        four byte character (emoji, CJK extension ideographs) unwritable. Saying it
        again after the connection is open is what actually sticks.
        """
        try:
            cursor = conn.cursor()
            cursor.execute("SET NAMES utf8mb4")
            cursor.close()
        except Exception as e:  # pragma: no cover - depends on server privileges
            logger.warning("Could not force the utf8mb4 session charset: %s", e)
        return self

    def _enable_wal(self, conn, attempts=20, delay=0.25):
        """Switch a SQLite connection to WAL, waiting out peers mid transaction.

        Workers and API processes started by one command reach this at the same
        moment. The mode is stored in the database file, so whichever process
        obtains the exclusive lock first applies it for all of them and the others
        only have to retry; giving up must not stop the process from starting.
        """
        for _ in range(attempts):
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                return True
            except Exception as e:
                if not is_busy_error(e):
                    raise
                time.sleep(delay)
        logger.warning("Could not enable WAL mode on %s: another process holds the "
                       "database, continuing with its current journal mode",
                       self.sqlite_path)
        return False

    def close(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            return
        self._local.conn = None
        with self._lock:
            for ident, other in list(self._all_connections.items()):
                if other is conn:
                    del self._all_connections[ident]
                    break
        self._close_quietly(conn)

    # -- statement execution ------------------------------------------------
    def _prepare(self, sql, params):
        has_params = bool(params)
        if self.backend == "mysql":
            sql = _adapt_for_mysql(sql, has_params)
        return sql, tuple(params) if has_params else ()

    def _cursor(self, conn, dictionary=False):
        """Open a cursor that cannot leave a result set behind.

        The MySQL connector refuses to hand out a second cursor while rows of the
        previous statement are still on the wire (``Unread result found``). Statements
        that the repositories run through ``execute`` can still return rows - a probe
        ``SELECT`` and every ``SELECT ... FOR UPDATE`` do - so rows are buffered and
        therefore consumed by closing the cursor instead of being fetched lazily.
        """
        if self.backend != "mysql":
            return conn.cursor()
        return conn.cursor(dictionary=dictionary, buffered=True)

    def execute(self, sql, params=()):
        """Run one statement, returning the affected row count.

        The mysql backend is opened in autocommit mode; statements issued inside
        a transaction() block stay uncommitted because the driver only commits
        on an explicit commit(), which the context manager performs.
        """
        conn = self.connect()
        prepared, bound = self._prepare(sql, params)
        cursor = self._cursor(conn)
        try:
            if bound:
                cursor.execute(prepared, bound)
            else:
                cursor.execute(prepared)
            return cursor.rowcount or 0
        finally:
            cursor.close()

    def execute_retry(self, sql, params=(), attempts=20, delay=0.25):
        """``execute`` that waits out a transient lock held by another process.

        Used for schema creation, which several processes may run simultaneously
        right after deployment.
        """
        for attempt in range(attempts):
            try:
                return self.execute(sql, params)
            except Exception as e:
                if self.backend != "sqlite" or not is_busy_error(e) or attempt == attempts - 1:
                    raise
                time.sleep(delay)
        return 0

    def insert(self, sql, params=()):
        """Run an INSERT and return lastrowid when the backend provides it."""
        conn = self.connect()
        prepared, bound = self._prepare(sql, params)
        cursor = self._cursor(conn)
        try:
            if bound:
                cursor.execute(prepared, bound)
            else:
                cursor.execute(prepared)
            return cursor.lastrowid
        finally:
            cursor.close()

    def query(self, sql, params=()):
        """Return all result rows as plain dictionaries."""
        conn = self.connect()
        prepared, bound = self._prepare(sql, params)
        cursor = self._cursor(conn, dictionary=True)
        try:
            if bound:
                cursor.execute(prepared, bound)
            else:
                cursor.execute(prepared)
            return [dict(row) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def query_one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql, params=(), default=None):
        row = self.query_one(sql, params)
        if not row:
            return default
        value = next(iter(row.values()))
        return default if value is None else value

    # -- transactions -------------------------------------------------------
    class _Transaction:
        def __init__(self, db):
            self.db = db
            self.conn = None

        def __enter__(self):
            self.conn = self.db.connect()
            if self.db.backend == "sqlite":
                # IMMEDIATE takes the write lock up front, which is what makes
                # lease claiming races between worker processes deterministic.
                self.conn.execute("BEGIN IMMEDIATE")
            else:
                self.conn.start_transaction()
            self.db._tx_depth += 1
            return self.conn

        def __exit__(self, exc_type, exc, tb):
            self.db._tx_depth -= 1
            if exc_type is None:
                self.conn.commit()
            else:
                self.conn.rollback()
            return False

    def transaction(self):
        return self._Transaction(self)

    def _in_tx(self):
        return self._tx_depth > 0

    # -- schema management --------------------------------------------------
    def init_schema(self):
        """Create tables and indexes, then record the schema version."""
        for statement in schema.statements(self.backend):
            self.execute_retry(statement)

        try:
            applied = self.scalar(
                "SELECT version FROM schema_version WHERE version = ?",
                (schema.SCHEMA_VERSION,), default=None)
            if applied is None:
                self.execute(
                    "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                    (schema.SCHEMA_VERSION, utcnow()))
                logger.info("Initialized %s schema at version %s",
                            self.backend, schema.SCHEMA_VERSION)
        except Exception as e:  # pragma: no cover - only on a broken store
            logger.warning("Could not record schema version: %s", e)
        self.check_compatible()
        return self.backend

    def table_exists(self, table):
        if self.backend == "sqlite":
            row = self.query_one(
                "SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (table,))
        else:
            row = self.query_one(
                "SELECT TABLE_NAME AS name FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ?", (table,))
        return row is not None

    def column_names(self, table):
        """Columns actually present in one physical table."""
        if self.backend == "sqlite":
            return [row["name"] for row in self.query("PRAGMA table_info(%s)" % table)]
        rows = self.query(
            "SELECT COLUMN_NAME AS name FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ?", (table,))
        return [row["name"] for row in rows]

    def check_compatible(self):
        """Report physical tables that do not match the expected schema.

        ``CREATE TABLE IF NOT EXISTS`` is deliberately silent about an existing
        table, which is what makes the store usable on a database created by the
        older ``services.data.dataset`` code (its ``datasets`` table carries the
        same columns). The trade off is that a stale, incompatible table would
        otherwise only show up as a confusing SQL error on the first request.
        """
        problems = []
        for table in schema.tables():
            if not self.table_exists(table):
                problems.append("%s: missing" % table)
                continue
            missing = set(schema.columns(table)) - set(self.column_names(table))
            if missing:
                problems.append("%s: missing columns %s" % (table, sorted(missing)))
        for problem in problems:
            logger.warning("Storage schema mismatch, %s", problem)
        return problems


# ---------------------------------------------------------------------------
# Process wide default instance

_default_db = None
_default_lock = threading.Lock()


def get_db():
    """Return the configured default database, creating it on first use."""
    global _default_db
    if _default_db is None:
        with _default_lock:
            if _default_db is None:
                _default_db = Database.from_config()
                _default_db.init_schema()
    return _default_db


def set_db(db):
    """Override the default database (used by tests and migration scripts)."""
    global _default_db
    with _default_lock:
        _default_db = db


def reset_db():
    global _default_db
    with _default_lock:
        if _default_db is not None:
            try:
                _default_db.close()
            except Exception:  # pragma: no cover
                pass
        _default_db = None
