#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Dataset metadata repository (DaaS catalog single source of truth).

Replaces the previous arrangement where a JSON file catalog and a MySQL table
were both written and could disagree. Storage is always this repository; the
file catalog is only a seed source used when the store is empty.
"""

import logging

from db import get_db, utcnow, json_dump, json_load
from services.data.local_catalog import infer_format

logger = logging.getLogger(__name__)

_COLUMNS = ("name", "description", "data_type", "path_or_table", "metadata",
            "created_at", "updated_at")


class DatasetRepository:
    def __init__(self, db=None):
        self.db = db or get_db()

    @staticmethod
    def _metadata(path_or_table, data_type, metadata):
        """Fill in the format the record readers dispatch on.

        Without it a caller registered through the API could be stored correctly
        and still fail to load later, so the extension is used as a default.
        """
        metadata = dict(metadata or {})
        if (data_type or "file") == "file" and not metadata.get("format") and path_or_table:
            metadata["format"] = infer_format(path_or_table)
        return metadata

    # -- reading ------------------------------------------------------------
    def _row_to_dict(self, row):
        if not row:
            return None
        return {
            "name": row["name"],
            "description": row.get("description", ""),
            "data_type": row.get("data_type", "file"),
            "path_or_table": row.get("path_or_table", ""),
            "metadata": json_load(row.get("metadata"), {}) or {},
        }

    def _filters(self, sector=None, q=None, fmt=None):
        where, params = [], []
        if sector:
            where.append("json_extract(metadata, '$.sector') = ?"
                         if self.db.backend == "sqlite"
                         else "JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.sector')) = ?")
            params.append(sector)
        if fmt:
            where.append("json_extract(metadata, '$.format') = ?"
                         if self.db.backend == "sqlite"
                         else "JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.format')) = ?")
            params.append(fmt)
        if q:
            # The wildcards are part of the bound parameter, so they need no
            # dialect specific escaping (only literal % inside SQL text does).
            needle = "%" + q + "%"
            where.append("(name LIKE ? OR description LIKE ?)")
            params.extend([needle, needle])
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        return clause, params

    def get(self, name):
        row = self.db.query_one("SELECT %s FROM datasets WHERE name = ?"
                                % ", ".join(_COLUMNS), (name,))
        return self._row_to_dict(row)

    def list(self, sector=None, q=None, fmt=None, limit=None, offset=0):
        clause, params = self._filters(sector=sector, q=q, fmt=fmt)
        sql = "SELECT %s FROM datasets%s ORDER BY name" % (", ".join(_COLUMNS), clause)
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params = list(params) + [int(limit), int(offset or 0)]
        return [self._row_to_dict(r) for r in self.db.query(sql, params)]

    def count(self, sector=None, q=None, fmt=None):
        clause, params = self._filters(sector=sector, q=q, fmt=fmt)
        return self.db.scalar("SELECT COUNT(*) FROM datasets%s" % clause, params, default=0)

    def sectors(self):
        """Sector -> dataset count, taken from the stored metadata."""
        items = self.db.query("SELECT metadata FROM datasets WHERE metadata IS NOT NULL")
        stats = {}
        for row in items:
            sector = (json_load(row.get("metadata"), {}) or {}).get("sector") or "unspecified"
            stats[sector] = stats.get(sector, 0) + 1
        return stats

    # -- writing ------------------------------------------------------------
    def add(self, name, description="", data_type="file", path_or_table="",
            metadata=None):
        """Insert a dataset. Returns False when the name is already taken."""
        now = utcnow()
        metadata = self._metadata(path_or_table, data_type, metadata)
        try:
            self.db.execute(
                "INSERT INTO datasets (name, description, data_type, path_or_table,"
                " metadata, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, description or "", data_type or "file", path_or_table or "",
                 json_dump(metadata or {}), now, now))
            return True
        except Exception as e:
            if self._is_duplicate(e):
                return False
            raise

    def update(self, name, description=None, data_type=None, path_or_table=None,
               metadata=None, merge_metadata=True):
        """Update the stored metadata of one dataset. Returns True when changed."""
        fields, params = [], []
        if description is not None:
            fields.append("description = ?")
            params.append(description)
        if data_type is not None:
            fields.append("data_type = ?")
            params.append(data_type)
        if path_or_table is not None:
            fields.append("path_or_table = ?")
            params.append(path_or_table)
        if metadata is not None:
            if merge_metadata:
                current = (self.get(name) or {}).get("metadata") or {}
                metadata = dict(current, **metadata)
            fields.append("metadata = ?")
            params.append(json_dump(metadata))
        if not fields:
            return False

        params.extend([utcnow(), name])
        affected = self.db.execute(
            "UPDATE datasets SET %s, updated_at = ? WHERE name = ?" % ", ".join(fields),
            params)
        return affected > 0

    def delete(self, name):
        return self.db.execute("DELETE FROM datasets WHERE name = ?", (name,)) > 0

    def upsert(self, name, description="", data_type="file", path_or_table="",
               metadata=None):
        """Insert or replace, used by catalog seeding and import endpoints."""
        metadata = self._metadata(path_or_table, data_type, metadata)
        if self.get(name):
            return self.update(name, description=description, data_type=data_type,
                               path_or_table=path_or_table, metadata=metadata,
                               merge_metadata=False)
        return self.add(name, description, data_type, path_or_table, metadata)

    def seed_from_catalog(self, entries):
        """Register file catalog entries that are not in storage yet."""
        added = 0
        for entry in entries:
            name = entry.get("name")
            if not name or self.get(name):
                continue
            if self.add(name, entry.get("description", ""), entry.get("data_type", "file"),
                        entry.get("path_or_table", ""), entry.get("metadata") or {}):
                added += 1
        if added:
            logger.info("Seeded %d dataset(s) from the file catalog", added)
        return added

    def _is_duplicate(self, exc):
        name = type(exc).__name__
        return "Integrity" in name or "Duplicate" in str(exc)
