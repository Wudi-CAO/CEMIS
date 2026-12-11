#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Ledger repository for the mocked chaincode service.

The mock keeps a transaction log rather than a chaincode world state; moving it
out of process memory gives the simulation three properties it previously lacked:

* records survive a restart and are visible to every API process
* each commit call is grouped into an increasing ``block_index``, so the log has
  a deterministic order that two observers agree on
* an optional ``idempotency_key`` makes a resubmit a no-op instead of a duplicate

Note that a row is still addressable by a caller supplied ``tx_id`` and may be
rewritten through it. That is the documented gap against real Fabric (immutability,
signatures, endorsement) recorded in the decision to keep the mock; this layer does
not pretend to close it.
"""

import logging
import uuid

from db import get_db, utcnow, json_dump, json_load

logger = logging.getLogger(__name__)

PENDING = "pending"
COMMITTED = "committed"

_FIELDS = ("seq", "tx_id", "tx_type", "payload", "status", "block_index",
           "idempotency_key", "source", "created_at", "committed_at")


class LedgerRepository:
    def __init__(self, db=None):
        self.db = db or get_db()

    # -- mapping ------------------------------------------------------------
    def _to_dict(self, row):
        if not row:
            return None
        tx_type = row.get("tx_type") or "unknown"
        return {
            "seq": row.get("seq"),
            "tx_id": row.get("tx_id"),
            # Both spellings are exposed: the SDK queues 'transaction_type' while
            # the original endpoints stored 'type'.
            "type": tx_type,
            "transaction_type": tx_type,
            "payload": json_load(row.get("payload"), {}) or {},
            "status": row.get("status", PENDING),
            "block_index": row.get("block_index"),
            "idempotency_key": row.get("idempotency_key"),
            "source": row.get("source", ""),
            "created_at": row.get("created_at"),
            "committed_at": row.get("committed_at"),
        }

    def _next_block(self):
        return int(self.db.scalar(
            "SELECT COALESCE(MAX(block_index), 0) FROM ledger_transactions",
            default=0) or 0) + 1

    # -- writing ------------------------------------------------------------
    def create_pending(self, tx_type, payload, tx_id=None, source="",
                       idempotency_key=None):
        """Record a transaction that has not been committed yet.

        A repeated ``idempotency_key`` answers with the row the first call stored:
        a client that retries because it never saw the response wants that
        identifier, and inserting again would only raise on the unique index.
        """
        if idempotency_key:
            known = self._by_idempotency(idempotency_key)
            if known:
                return self.get(known["tx_id"])

        tx_id = tx_id or str(uuid.uuid4())
        now = utcnow()
        self.db.execute(
            "INSERT INTO ledger_transactions (tx_id, tx_type, payload, status, source,"
            " idempotency_key, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tx_id, tx_type or "unknown", json_dump(payload), PENDING, source,
             idempotency_key, now))
        return self.get(tx_id)

    def submit(self, transactions, source=""):
        """Commit full transaction objects as one block.

        Args:
            transactions (list[dict]): objects carrying tx_id / transaction_type
                (or type) / data (or payload), optionally an idempotency_key
            source (str): free form origin marker for auditing

        Returns:
            dict: committed ids, skipped idempotency keys, ids already committed
                with the same content, and the assigned block index
        """
        committed, duplicates, unchanged = [], [], []
        with self.db.transaction():
            block_index = self._next_block()
            now = utcnow()
            for tx in transactions:
                tx_id = tx.get("tx_id")
                tx_type = tx.get("transaction_type") or tx.get("type") or "unknown"
                payload = tx.get("data", tx.get("payload", {}))
                key = tx.get("idempotency_key")

                if key and self._by_idempotency(key):
                    duplicates.append(key)
                    continue

                existing = self.get(tx_id) if tx_id else None
                if existing:
                    # Resubmitting an already committed transaction with the same
                    # body is a client retry, not a new event: moving it to a later
                    # block would rewrite the history every other observer read.
                    if existing["status"] == COMMITTED and existing["payload"] == payload:
                        unchanged.append(tx_id)
                        continue
                    self.db.execute(
                        "UPDATE ledger_transactions SET tx_type = ?, payload = ?,"
                        " status = ?, block_index = ?, committed_at = ?, source = ?"
                        " WHERE tx_id = ?",
                        (tx_type, json_dump(payload), COMMITTED, block_index, now,
                         source or "", tx_id))
                    committed.append(tx_id)
                    continue

                tx_id = tx_id or str(uuid.uuid4())
                self.db.execute(
                    "INSERT INTO ledger_transactions (tx_id, tx_type, payload, status,"
                    " block_index, idempotency_key, source, created_at, committed_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (tx_id, tx_type, json_dump(payload), COMMITTED, block_index,
                     key, source or "", tx.get("created_at") or now, now))
                committed.append(tx_id)

        if committed:
            logger.info("Committed block %s with %d transaction(s), %d duplicate(s),"
                        " %d unchanged", block_index, len(committed), len(duplicates),
                        len(unchanged))
        return {"committed": committed, "duplicates": duplicates,
                "unchanged": unchanged,
                "block_index": block_index if committed else None}

    def commit_ids(self, tx_ids):
        """Flip queued pending transactions to committed (two phase API)."""
        committed = []
        with self.db.transaction():
            block_index = self._next_block()
            now = utcnow()
            for tx_id in tx_ids:
                affected = self.db.execute(
                    "UPDATE ledger_transactions SET status = ?, block_index = ?,"
                    " committed_at = ? WHERE tx_id = ? AND status = ?",
                    (COMMITTED, block_index, now, tx_id, PENDING))
                if affected:
                    committed.append(tx_id)
        return {"committed": committed, "block_index": block_index if committed else None}

    # -- reading ------------------------------------------------------------
    def get(self, tx_id):
        return self._to_dict(self.db.query_one(
            "SELECT %s FROM ledger_transactions WHERE tx_id = ?" % ", ".join(_FIELDS),
            (tx_id,)))

    def _by_idempotency(self, key):
        return self.db.query_one(
            "SELECT tx_id FROM ledger_transactions WHERE idempotency_key = ?", (key,))

    def list(self, tx_type=None, status=None, limit=None, offset=0):
        where, params = [], []
        if tx_type:
            where.append("tx_type = ?")
            params.append(tx_type)
        if status:
            where.append("status = ?")
            params.append(status)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        sql = "SELECT %s FROM ledger_transactions%s ORDER BY seq" % (
            ", ".join(_FIELDS), clause)
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params = list(params) + [int(limit), int(offset or 0)]
        return [self._to_dict(r) for r in self.db.query(sql, params)]

    def pending(self):
        return self.list(status=PENDING)

    def count(self, status=None):
        if status:
            return self.db.scalar(
                "SELECT COUNT(*) FROM ledger_transactions WHERE status = ?",
                (status,), default=0)
        return self.db.scalar("SELECT COUNT(*) FROM ledger_transactions", default=0)

    def blocks(self, limit=20):
        """Most recent mock blocks with their transaction counts."""
        rows = self.db.query(
            "SELECT block_index, COUNT(*) AS transactions,"
            " MIN(committed_at) AS committed_at FROM ledger_transactions"
            " WHERE block_index IS NOT NULL GROUP BY block_index"
            " ORDER BY block_index DESC LIMIT ?", (int(limit),))
        return list(reversed(rows))
