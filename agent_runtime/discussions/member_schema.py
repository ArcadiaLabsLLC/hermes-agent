"""The discussion member table's columns and the record a member row reads as."""
from __future__ import annotations

import sqlite3

__layer__ = "stores"

MEMBER_COLUMNS = """(
    run_id TEXT NOT NULL, member_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
    install_id TEXT NOT NULL, instance_id TEXT, persona_id TEXT,
    profile TEXT NOT NULL, display_name TEXT NOT NULL, handle TEXT NOT NULL,
    session_id TEXT NOT NULL, seat INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('joining','active','removing','removed')),
    binding_json TEXT,
    PRIMARY KEY(run_id,member_id), UNIQUE(run_id,ordinal), UNIQUE(run_id,session_id),
    CHECK((instance_id IS NOT NULL AND persona_id IS NOT NULL AND binding_json IS NULL)
       OR (instance_id IS NULL AND persona_id IS NULL AND binding_json IS NOT NULL)))"""


def member_record(row: sqlite3.Row) -> dict:
    result = dict(row)
    result.pop("binding_json", None)  # a column only the retired profile groups filled
    return result
