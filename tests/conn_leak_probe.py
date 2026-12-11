#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only

Check that a burst of HTTP requests does not leave one server connection behind.

The store keeps its connection thread local, which is right for concurrency but was
unbounded in cost: an HTTP server answering every request on a new thread created a
new MySQL connection per request and never retired it, until MariaDB rejected
further connections with error 1040 (too many connections). This script asks the
server itself how many connections are open around a request burst, so the fix is
measured rather than assumed.

Usage:
    python tests/conn_leak_probe.py [--base-url http://127.0.0.1:5000] [--requests 120]
"""

import argparse
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
NEW_ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(NEW_ROOT, 'src', 'cloud'))

# the probe talks to the server directly, so it needs the stack's own settings
os.environ['CEMIS_DB_BACKEND'] = 'mysql'
os.environ.setdefault('CEMIS_DB_CREDENTIALS',
                      os.path.join(NEW_ROOT, 'data', 'mysql_credentials.env'))

PATHS = [
    '/api/datacenter/datasets?limit=1',
    '/api/datacenter/datasets/stats',
    '/api/computing/calc/sectors',
    '/api/computing/queue/stats',
    '/api/chaincode/blocks?limit=1',
]

#: the API process and the workers keep a few connections of their own; what must
#: not happen is one more connection per completed request
TOLERANCE = 6

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  | " + str(detail) if detail else ""))


def read_variables(names):
    """Global status and variable values, keyed by name."""
    from db import Database
    db = Database.from_config()
    placeholders = ", ".join(["?"] * len(names))
    rows = db.query("SHOW GLOBAL STATUS WHERE Variable_name IN (%s)" % placeholders,
                    tuple(names))
    rows += db.query("SHOW VARIABLES WHERE Variable_name IN (%s)" % placeholders,
                     tuple(names))
    values = {}
    for row in rows:
        key = row.get('Variable_name') or row.get('variable_name')
        value = row.get('Value') or row.get('variable_value')
        values[str(key)] = str(value)
    db.close()
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:5000')
    parser.add_argument('--requests', type=int, default=120)
    args = parser.parse_args()

    names = ['Threads_connected', 'Max_used_connections', 'Aborted_clients',
             'max_connections']
    before = read_variables(names)
    print("before: %s" % {k: before.get(k) for k in names})

    failed = 0
    for index in range(args.requests):
        path = PATHS[index % len(PATHS)]
        try:
            with urllib.request.urlopen(args.base_url + path, timeout=20) as response:
                response.read()
        except (urllib.error.URLError, OSError) as e:
            failed += 1
            print("request %d on %s failed: %s" % (index, path, e))
            if failed > 3:
                break

    after = read_variables(names)
    print("after:  %s" % {k: after.get(k) for k in names})

    connected_before = int(before.get('Threads_connected', 0))
    connected_after = int(after.get('Threads_connected', 0))
    peak_before = int(before.get('Max_used_connections', 0))
    peak_after = int(after.get('Max_used_connections', 0))
    ceiling = int(after.get('max_connections', 0))

    check("every request was answered", failed == 0,
          "failures=%d/%d (1040 too many connections would appear here)"
          % (failed, args.requests))
    check("connections do not grow one per request",
          connected_after - connected_before <= TOLERANCE,
          "Threads_connected %d -> %d over %d requests (tolerance %d)"
          % (connected_before, connected_after, args.requests, TOLERANCE))
    check("the burst did not raise the connection high water mark",
          peak_after - peak_before <= TOLERANCE,
          "Max_used_connections %d -> %d over %d requests, max_connections=%d "
          "(the starting value already includes the earlier leaking run)"
          % (peak_before, peak_after, args.requests, ceiling))
    check("no client was left hanging",
          int(after.get('Aborted_clients', 0)) - int(before.get('Aborted_clients', 0))
          <= TOLERANCE,
          "Aborted_clients %s -> %s"
          % (before.get('Aborted_clients'), after.get('Aborted_clients')))

    passed = sum(1 for r in RESULTS if r)
    print("\nCONNECTION LEAK PROBE: %d/%d checks passed" % (passed, len(RESULTS)))
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == '__main__':
    main()
