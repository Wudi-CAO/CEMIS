#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Create the CEMIS store schema on a MySQL or MariaDB server.

The administrator password is only used by this script: it is read from the
environment (or asked for without echoing) and never written anywhere. The
application account gets its own password, which is stored in a git ignored file
under ``data/`` so that the API and worker processes can pick it up through the
usual ``CEMIS_DB_*`` environment variables.

Usage (PowerShell):
    $env:CEMIS_DB_ADMIN_PASSWORD = '...'
    python src/cloud/run/init_mysql_store.py --database cemis_store --user cemis

Then load the printed credential file into the session before starting services.
"""

import argparse
import getpass
import os
import secrets
import string
import sys

current_dir = os.path.dirname(os.path.abspath(__file__))
cloud_dir = os.path.abspath(os.path.join(current_dir, '..'))
sys.path.insert(0, cloud_dir)

NEW_ROOT = os.path.abspath(os.path.join(cloud_dir, '..', '..'))
CREDENTIAL_FILE = os.path.join(NEW_ROOT, 'data', 'mysql_credentials.env')


def app_password(args):
    """Reuse the account password when no account is created, else make one."""
    if args.no_create_user:
        # the services will connect with the credentials that are already present
        return os.environ.get('CEMIS_DB_PASSWORD') or os.environ.get('CEMIS_DB_APP_PASSWORD') or ''
    supplied = os.environ.get('CEMIS_DB_APP_PASSWORD', '')
    if supplied:
        return supplied
    alphabet = string.ascii_letters + string.digits + '!#$%&*+-'
    return ''.join(secrets.choice(alphabet) for _ in range(20))


def admin_connect(args):
    """Connect as an administrator, without forcing a database into existence."""
    import mysql.connector
    password = os.environ.get('CEMIS_DB_ADMIN_PASSWORD') or \
        getpass.getpass("password for %s@%s: " % (args.admin_user, args.host))
    kwargs = dict(host=args.host, port=args.port, user=args.admin_user,
                  password=password, charset='utf8mb4', autocommit=True,
                  connection_timeout=10)
    if args.auth_plugin:
        kwargs['auth_plugin'] = args.auth_plugin
    if args.use_pure:
        kwargs['use_pure'] = True
    try:
        return password, mysql.connector.connect(**kwargs)
    except RuntimeError as e:
        # the C extension cannot translate every server error into an exception
        print('C extension failed (%s), retrying with the pure Python driver' % e)
        kwargs['use_pure'] = True
        args.use_pure = True
        return password, mysql.connector.connect(**kwargs)


def create_objects(conn, args, password):
    """Create database, user and privileges; all statements are idempotent.

    The account running this is not necessarily an administrator: a deployment where
    the application owner may create its own schema only reaches the ``CREATE
    DATABASE`` line, so the user management and its ``FLUSH`` are best effort.
    """
    cursor = conn.cursor()
    cursor.execute("CREATE DATABASE IF NOT EXISTS `%s` "
                   "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci" % args.database)
    cursor.execute("ALTER DATABASE `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                   % args.database)
    if not args.no_create_user:
        cursor.execute("CREATE USER IF NOT EXISTS '%s'@'%s' IDENTIFIED BY '%s'"
                       % (args.user, args.user_host, password.replace("'", "''")))
        cursor.execute("ALTER USER '%s'@'%s' IDENTIFIED BY '%s'"
                       % (args.user, args.user_host, password.replace("'", "''")))
        # the store needs DDL because the tables are created on first start
        cursor.execute("GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, ALTER, DROP "
                       "ON `%s`.* TO '%s'@'%s'" % (args.database, args.user, args.user_host))
        cursor.execute("FLUSH PRIVILEGES")
    cursor.close()


def report_charset(conn):
    """Warn about a server that would silently downgrade the session charset.

    ``init_connect`` runs for every user without the SUPER privilege, so a server
    configured with ``init-connect='SET NAMES utf8'`` overrides the utf8mb4 the
    driver requests and limits stored text to the UTF-8 basic plane.
    """
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SHOW VARIABLES WHERE Variable_name IN "
                   "('character_set_server','collation_server','init_connect','version')")
    values = {row['Variable_name']: row['Value'] for row in cursor.fetchall()}
    cursor.close()
    notes = []
    if str(values.get('character_set_server', '')).lower() not in ('utf8mb4',):
        notes.append("character_set_server=%s (utf8mb4 recommended)"
                     % values.get('character_set_server'))
    if values.get('init_connect'):
        notes.append("init_connect='%s' overrides the client charset for normal users"
                     % values['init_connect'])
    for note in notes:
        print('WARNING: %s' % note)
    return values, notes


def schema_tables():
    """Table names the schema module actually creates (not a hand kept list)."""
    from db import schema
    return list(schema.tables())


def verify_store(args):
    """Create the schema with the application account and probe the queue SQL."""
    from db import Database
    from services.store import JobRepository, LedgerRepository, DatasetRepository

    db = Database('mysql', mysql={
        'host': args.host, 'port': args.port, 'user': args.user,
        'password': args.password, 'database': args.database,
        'auth_plugin': args.auth_plugin or '', 'use_pure': bool(args.use_pure)})
    db.init_schema()

    print('server            : %s' % db.server_version())
    print('flavour           : %s' % ('MariaDB' if db.is_mariadb else 'MySQL'))
    print('FOR UPDATE SKIP LOCKED available: %s' % db.supports_skip_locked)
    mismatch = db.check_compatible()
    print('schema mismatch   : %s' % (mismatch or 'none'))

    jobs = JobRepository(db, lease_seconds=30, max_attempts=2)
    probe = 'init-probe'
    jobs.db.execute('DELETE FROM jobs WHERE id = ?', (probe,))
    jobs.create(probe, 'power', 'power_GHG', command=['true'])
    claimed = jobs.claim('init-probe-worker')
    finished = bool(claimed) and jobs.finish(probe, 'init-probe-worker', 'completed',
                                            exit_code=0)
    jobs.db.execute('DELETE FROM jobs WHERE id = ?', (probe,))
    print('claim/finish probe: %s' % ('ok' if finished else 'FAILED'))

    print('tables            : %s' % ', '.join(
        t for t in schema_tables()
        if db.table_exists(t)))
    print('counts            : datasets=%d jobs=%d ledger=%d'
          % (DatasetRepository(db).count(), len(jobs.list(limit=1000)),
             LedgerRepository(db).count()))
    db.close()
    return bool(finished) and not mismatch


def write_credentials(args):
    """Store the connection settings where the services expect them."""
    lines = [
        '# generated by src/cloud/run/init_mysql_store.py - do not commit',
        'CEMIS_DB_BACKEND=mysql',
        'CEMIS_DB_HOST=%s' % args.host,
        'CEMIS_DB_PORT=%s' % args.port,
        'CEMIS_DB_NAME=%s' % args.database,
        'CEMIS_DB_USER=%s' % args.user,
        'CEMIS_DB_PASSWORD=%s' % args.password,
    ]
    if args.auth_plugin:
        lines.append('CEMIS_DB_AUTH_PLUGIN=%s' % args.auth_plugin)
    if args.use_pure:
        lines.append('CEMIS_DB_USE_PURE=1')
    target = args.credentials_file or CREDENTIAL_FILE
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines) + '\n')
    print('credentials       : %s' % target)


def load_into_config(args):
    """Make config.py read the new settings even when run by scripts."""
    os.environ['CEMIS_DB_BACKEND'] = 'mysql'
    os.environ['CEMIS_DB_HOST'] = args.host
    os.environ['CEMIS_DB_PORT'] = str(args.port)
    os.environ['CEMIS_DB_NAME'] = args.database
    os.environ['CEMIS_DB_USER'] = args.user
    os.environ['CEMIS_DB_PASSWORD'] = args.password


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--host', default=os.environ.get('CEMIS_DB_HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.environ.get('CEMIS_DB_PORT', '3306')))
    parser.add_argument('--admin-user', default='root')
    parser.add_argument('--database', default='cemis_store')
    parser.add_argument('--user', default='cemis')
    parser.add_argument('--user-host', default='%')
    parser.add_argument('--no-create-user', action='store_true',
                        help='only create the database and its schema')
    parser.add_argument('--auth-plugin', default='',
                        help='pin the authentication plugin, e.g. mysql_native_password')
    parser.add_argument('--use-pure', action='store_true',
                        help='force the pure Python driver instead of the C extension')
    parser.add_argument('--credentials-file',
                        default=os.environ.get('CEMIS_DB_CREDENTIALS', ''),
                        help='where to write the settings; a separate file keeps a '
                             'test store apart from the production one')
    args = parser.parse_args()

    password, conn = admin_connect(args)
    # generated once: the created account and the credential file have to agree
    args.password = app_password(args)
    try:
        report_charset(conn)
        try:
            create_objects(conn, args, args.password)
        except Exception as e:
            # a missing privilege is not fatal when the database is already there;
            # the schema check below decides whether the store is usable
            print('WARNING: server side setup incomplete (%s)' % e)
    finally:
        conn.close()

    load_into_config(args)
    write_credentials(args)
    ok = verify_store(args)
    print('\n%s' % ('MYSQL STORE READY' if ok else 'MYSQL STORE CHECK FAILED'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
