"""Single serving-install authority. Snapshot, CAS and replay receipt share a transaction."""
from __future__ import annotations

import sqlite3
from contextlib import closing

from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.locations import work_dir

__layer__ = "stores"
LIMIT = 8


def refusal(link, present, available, count):
    if not link:
        return None if present else Reason.BOARD_NOT_LINKED
    if present:
        return Reason.BOARD_ALREADY_LINKED
    if not available:
        return Reason.BOARD_UNAVAILABLE
    if count >= LIMIT:
        return Reason.BOARD_LINK_LIMIT
    return None


def _link_transaction(db, key, inventory, change, live):
    db.execute("BEGIN IMMEDIATE" if change else "BEGIN")
    if change:
        db.execute("CREATE TABLE IF NOT EXISTS links (scope TEXT, install TEXT, owner TEXT, slot TEXT,"
                   " binding TEXT, PRIMARY KEY(scope,install,owner,slot))")
        db.execute("CREATE TABLE IF NOT EXISTS receipts (scope TEXT, request TEXT, intent TEXT,"
                   " PRIMARY KEY(scope,request))")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='links'").fetchone():
        return {}, fingerprint([key, 0, list(inventory.items())]), False
    rows = db.execute("SELECT install,owner,slot,binding FROM links WHERE scope=? ORDER BY rowid", (key,))
    linked = {(install, owner, slot): binding for install, owner, slot, binding in rows}
    generation = db.execute("SELECT COUNT(*) FROM receipts WHERE scope=?", (key,)).fetchone()[0]
    revision = fingerprint([key, generation, list(inventory.items())])
    if not change:
        return linked, revision, False
    link, board, expected, request = change
    intent = fingerprint([link, board, expected])
    prior = db.execute("SELECT intent FROM receipts WHERE scope=? AND request=?", (key, request)).fetchone()
    if prior:
        if prior[0] != intent:
            raise WorkRefused(Reason.CONFLICT)
        return linked, revision, True
    if expected != revision:
        raise WorkRefused(Reason.LINKS_CHANGED)
    denied = refusal(link, board in linked, board in inventory, len(linked))
    if denied:
        raise WorkRefused(denied)
    live()
    if link:
        linked[board] = inventory[board]
        db.execute("INSERT INTO links VALUES(?,?,?,?,?)", (key, *board, linked[board]))
    else:
        del linked[board]
        db.execute("DELETE FROM links WHERE scope=? AND install=? AND owner=? AND slot=?", (key, *board))
    db.execute("INSERT INTO receipts VALUES(?,?,?)", (key, request, intent))
    return linked, fingerprint([key, generation + 1, list(inventory.items())]), True


def transact(key, bindings, change, live):
    path = work_dir() / "board-links.sqlite3"
    inventory = dict(sorted(bindings.items()))
    try:
        if not change and not path.exists():
            return {}, fingerprint([key, 0, list(inventory.items())]), False
        if change:
            path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=5)) as db, db:
            return _link_transaction(db, key, inventory, change, live)
    except (OSError, sqlite3.Error) as exc:
        raise WorkRefused(Reason.LINK_AUTHORITY_UNAVAILABLE) from exc
