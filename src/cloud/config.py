#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import os

# Configuration file for the cloud services

# Web API server configuration
API_PORT = int(os.environ.get('CEMIS_API_PORT', '5000'))
API_DEBUG = os.environ.get('CEMIS_API_DEBUG', '0') == '1'

# Data center configuration
DATACENTER_REMOTE_HOST = ""
DATACENTER_APP_ID = ""
DATACENTER_APP_SECRET = ""

# Data file address
DATA_STORE_ROOT_DIR = r""

# ---------------------------------------------------------------------------
# Metadata / job / ledger storage
#
#   DB_BACKEND = 'mysql'  production, uses the DB_* settings below
#   DB_BACKEND = 'sqlite' local development and automated tests (stdlib driver)
#   DB_BACKEND = ''       auto detect: mysql when DB_HOST is set, else sqlite
#
# The SQLite file acts as the mock database backend in tests, so it must live
# inside the repository data directory instead of a temp folder.
_NEW_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def _load_credential_file():
    """Import the connection settings written by ``init_mysql_store.py``.

    Deployments that inject secrets through their orchestrator are unaffected
    because values already present in the environment always win, and the file is
    generated only by the administrator running that script. Set
    ``CEMIS_DB_CREDENTIALS`` to point somewhere else.
    """
    path = os.environ.get('CEMIS_DB_CREDENTIALS') or \
        os.path.join(_NEW_ROOT, 'data', 'mysql_credentials.env')
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            lines = handle.readlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if key.startswith('CEMIS_') and key not in os.environ:
            os.environ[key] = value.strip()


_load_credential_file()

DB_BACKEND = os.environ.get('CEMIS_DB_BACKEND', '').strip().lower()
DB_SQLITE_PATH = os.environ.get('CEMIS_DB_SQLITE_PATH') or \
    os.path.join(_NEW_ROOT, 'data', 'cemis_store.db')

# Database configuration
DB_HOST = os.environ.get('CEMIS_DB_HOST', '')
DB_PORT = int(os.environ.get('CEMIS_DB_PORT', '3306'))
DB_USER = os.environ.get('CEMIS_DB_USER', '')
DB_PASSWORD = os.environ.get('CEMIS_DB_PASSWORD', '')
DB_NAME = os.environ.get('CEMIS_DB_NAME', '')
# Local MariaDB builds and newer MySQL releases negotiate different authentication
# plugins, and the C extension of the connector reports some server errors as an
# opaque RuntimeError. Both are pinned here rather than in the code so that one
# environment file describes a server completely.
DB_AUTH_PLUGIN = os.environ.get('CEMIS_DB_AUTH_PLUGIN', '')
DB_USE_PURE = os.environ.get('CEMIS_DB_USE_PURE', '0') == '1'

# Every request thread gets its own driver connection, so an HTTP server that
# spawns a thread per request would otherwise hold on to one server slot per
# request until the server rejects further connections.
DB_MAX_CONNECTIONS = int(os.environ.get('CEMIS_DB_MAX_CONNECTIONS', '16'))

# ---------------------------------------------------------------------------
# CaaS job queue
#
# Job state and mutual exclusion always live in the database (rows are claimed
# with a time-bounded lease), so the message broker below is only a wakeup
# notification channel used to avoid idle polling. Swapping the broker never
# changes the queue semantics.
JOB_LEASE_SECONDS = int(os.environ.get('CEMIS_JOB_LEASE_SECONDS', '900'))
JOB_MAX_ATTEMPTS = int(os.environ.get('CEMIS_JOB_MAX_ATTEMPTS', '2'))
JOB_POLL_INTERVAL = float(os.environ.get('CEMIS_JOB_POLL_INTERVAL', '2'))
WORKER_HEARTBEAT_SECONDS = int(os.environ.get('CEMIS_WORKER_HEARTBEAT_SECONDS', '30'))
WORKER_CONCURRENCY = int(os.environ.get('CEMIS_WORKER_CONCURRENCY', '1'))

# MQ server configuration (legacy AMQP helper, see utils/remote.py)
MQ_HOST = "127.0.0.1"
MQ_PORT = 5672

# Notification transport: 'none' (poll only) or 'mqtt' (EMQX / any MQTT broker)
JOB_NOTIFY_BACKEND = os.environ.get('CEMIS_JOB_NOTIFY_BACKEND', 'none').strip().lower()
MQTT_HOST = os.environ.get('CEMIS_MQTT_HOST', '127.0.0.1')
MQTT_PORT = int(os.environ.get('CEMIS_MQTT_PORT', '1883'))
MQTT_USER = os.environ.get('CEMIS_MQTT_USER', '')
MQTT_PASSWORD = os.environ.get('CEMIS_MQTT_PASSWORD', '')
MQTT_TOPIC = os.environ.get('CEMIS_MQTT_TOPIC', 'cemis/job/queued')

# MOVES database configuration
MOVES_FACTOR_DB = ""
MOVES_OUTPUT_DB = ""

# Supported data formats
SUPPORTED_FORMATS = ["csv", "xlsx", "nc"]