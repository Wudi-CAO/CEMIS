#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Database access layer shared by the CEMIS cloud services.

Public helpers are re-exported here so callers write ``from db import get_db``
rather than reaching into the implementation modules.
"""

from .database import (
    Database,
    get_db,
    set_db,
    reset_db,
    utcnow,
    parse_time,
    plus_seconds,
    json_dump,
    json_load,
    config_value,
)
from . import schema

__all__ = [
    "Database",
    "get_db",
    "set_db",
    "reset_db",
    "schema",
    "utcnow",
    "parse_time",
    "plus_seconds",
    "json_dump",
    "json_load",
    "config_value",
]
