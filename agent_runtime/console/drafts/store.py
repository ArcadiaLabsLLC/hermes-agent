"""Bounded derived payloads and durable attempt receipts, never chat history."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
from uuid import uuid4

from agent_runtime.console.drafts.settings import SuggestionRefused

#: This process's identity for the stand-in probe below: a pid alone cannot tell this process from
#: an earlier one the OS gave the same pid.
_PROCESS_TOKEN = uuid4().hex


def single_process_probe(pid: int | None = None, token: str | None = None):
    """The phone's liveness: the embedded serve is the ONLY Hermes process on the device, so a
    ``generating`` row is live exactly when THIS process wrote it, and any other writer -- another
    pid, or this pid under an earlier token -- was an earlier process the OS killed.

    Not ``pid_exists_stdlib``: on iOS it spawns ``ps`` (no ``/proc``), a subprocess the phone gate
    refuses, and an app sandbox cannot see a foreign pid anyway. ``cmdline`` stays unknown."""
    own_pid = os.getpid() if pid is None else pid
    own_token = _PROCESS_TOKEN if token is None else token
    return SimpleNamespace(alive=lambda other: other == own_pid,
                           start_time=lambda other: own_token if other == own_pid else None,
                           cmdline=lambda _pid: None)


__layer__ = "stores"


def attempt_key(subject: dict, source: dict, revision: str) -> str:
    return hashlib.sha256(json.dumps([subject, source["source_turn_id"], source["source_revision"], revision, 1],
                                    sort_keys=True).encode()).hexdigest()


def suggestions_db(home: Path) -> Path:
    """Where a Hermes home keeps its draft attempts."""
    return Path(home) / "state" / "console_suggestions.sqlite3"


def erase_session(path: Path, session_id: str) -> None:
    """Forget every draft attempt of one chat (the chat was deleted); no liveness is read."""
    if not path.exists():
        return
    with _transaction(path) as db:
        db.execute("DELETE FROM attempts WHERE json_extract(subject, '$.session_id')=?", (session_id,))


@contextmanager
def _transaction(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=0.2)
    db.row_factory = sqlite3.Row
    try:
        # Every operation already takes a short SQLite write transaction.
        # Changing journal mode on each connection races on a cold database;
        # keep its existing/default mode and let SQLite serialize writers.
        db.execute("CREATE TABLE IF NOT EXISTS attempts (key TEXT PRIMARY KEY, subject TEXT NOT NULL, "
                   "source_time REAL NOT NULL, created REAL NOT NULL, state TEXT NOT NULL, "
                   "entry_id TEXT NOT NULL, revision INTEGER NOT NULL, text TEXT, reason TEXT, "
                   "pid INTEGER, started TEXT, usage TEXT)")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


class SuggestionStore:
    """The attempts of one home. *probe* says whether the process that left an attempt
    ``generating`` still runs (``alive``, ``start_time``): the caller that owns process identity
    hands it in -- the desktop serve its pid registry's probe, the phone :func:`single_process_probe`."""

    def __init__(self, path: Path, *, probe, clock=time.time, receipt_limit=4096, payload_limit=256):
        self.path = path
        self.clock = clock
        self.receipt_limit = receipt_limit
        self.payload_limit = payload_limit
        self.probe = probe
        self.pid = os.getpid()
        self.started = None

    def transaction(self):
        return _transaction(self.path)

    def _prune(self, db):
        now = self.clock()
        for row in db.execute("SELECT key,pid,started FROM attempts WHERE state='generating'").fetchall():
            alive = self.probe.alive(row["pid"])
            started = self.probe.start_time(row["pid"]) if alive else None
            if alive is False or (started is not None and json.dumps(started) != row["started"]):
                db.execute("UPDATE attempts SET state='unavailable', reason='uncertain_dispatch' WHERE key=?", (row["key"],))
        db.execute("DELETE FROM attempts WHERE state!='generating' AND source_time<?", (now - 7 * 86400,))
        db.execute("UPDATE attempts SET text=NULL WHERE source_time<?", (now - 86400,))

    def claim(self, key: str, subject: dict, source_time: float) -> str:
        if self.started is None:
            self.started = self.probe.start_time(self.pid)
        with self.transaction() as db:
            self._prune(db)
            if db.execute("SELECT 1 FROM attempts WHERE key=?", (key,)).fetchone():
                return "existing"
            if db.execute("SELECT count(*) FROM attempts").fetchone()[0] >= self.receipt_limit:
                return "capacity_limited"
            subject_key = json.dumps(subject, sort_keys=True)
            running = db.execute("SELECT subject FROM attempts WHERE state='generating'").fetchall()
            if len(running) >= 2 or any(row[0] == subject_key for row in running):
                return "capacity_limited"
            db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (key, subject_key, source_time, self.clock(), "generating", uuid4().hex, 1,
                        None, None, self.pid, json.dumps(self.started), None))
            return "claimed"

    def read(self, key: str) -> dict | None:
        with self.transaction() as db:
            row = db.execute("SELECT * FROM attempts WHERE key=?", (key,)).fetchone()
            if row is None:
                return None
            state = row["state"]
            result = {"state": state, "entry_id": row["entry_id"], "entry_revision": row["revision"]}
            if state == "ready":
                if row["text"] is None or self.clock() - row["source_time"] > 86400:
                    return {"state": "none", "reason": "expired"}
                result["text"] = row["text"]
            if row["reason"]:
                result["reason"] = row["reason"]
            if row["usage"]:
                result["usage"] = json.loads(row["usage"])
            return result

    def finish(self, key: str, *, text: str | None = None, reason: str | None = None, usage: dict | None = None):
        state = "unavailable" if reason else ("ready" if text else "none")
        with self.transaction() as db:
            db.execute("UPDATE attempts SET state=?,text=?,reason=?,usage=? WHERE key=? AND state='generating'",
                       (state, text, reason or (None if text else "no_useful_suggestion"),
                        json.dumps(usage) if usage else None, key))
            db.execute("UPDATE attempts SET text=NULL WHERE key IN (SELECT key FROM attempts WHERE text IS NOT NULL "
                       "ORDER BY created DESC LIMIT -1 OFFSET ?)", (self.payload_limit,))

    def dismiss(self, key: str, entry_id: str, revision: int):
        with self.transaction() as db:
            row = db.execute("SELECT entry_id,revision,state FROM attempts WHERE key=?", (key,)).fetchone()
            if row is None or row["entry_id"] != entry_id or row["revision"] != revision:
                raise SuggestionRefused("stale_revision")
            db.execute("UPDATE attempts SET state='none',text=NULL,reason='dismissed' WHERE key=?", (key,))

    def erase(self, subject: dict):
        with self.transaction() as db:
            db.execute("DELETE FROM attempts WHERE subject=?", (json.dumps(subject, sort_keys=True),))
