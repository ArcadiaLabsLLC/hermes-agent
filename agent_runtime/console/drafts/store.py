"""Bounded in-memory draft attempts of one serve process, never chat history and never on disk."""
from __future__ import annotations

import hashlib
import json
from threading import Lock
import time
from uuid import uuid4

from agent_runtime.console.drafts.settings import SuggestionRefused

__layer__ = "stores"


def attempt_key(subject: dict, source: dict, revision: str) -> str:
    return hashlib.sha256(json.dumps([subject, source["source_turn_id"], source["source_revision"], revision, 1],
                                    sort_keys=True).encode()).hexdigest()


class SuggestionStore:
    """The attempts of one serve process, kept in memory under one lock. Only this process holds attempts, so a
    ``generating`` attempt is always live; a draft's text expires after a day, a finished receipt after a week."""

    def __init__(self, *, clock=time.time, receipt_limit=4096, payload_limit=256):
        self.clock = clock
        self.receipt_limit = receipt_limit
        self.payload_limit = payload_limit
        self._lock = Lock()
        self._attempts: dict[str, dict] = {}

    def _prune(self):
        now = self.clock()
        for key in [key for key, row in self._attempts.items()
                    if row["state"] != "generating" and row["source_time"] < now - 7 * 86400]:
            del self._attempts[key]
        for row in self._attempts.values():
            if row["source_time"] < now - 86400:
                row["text"] = None

    def claim(self, key: str, subject: dict, source_time: float) -> str:
        with self._lock:
            self._prune()
            if key in self._attempts:
                return "existing"
            if len(self._attempts) >= self.receipt_limit:
                return "capacity_limited"
            subject_key = json.dumps(subject, sort_keys=True)
            running = [row["subject"] for row in self._attempts.values() if row["state"] == "generating"]
            if len(running) >= 2 or subject_key in running:
                return "capacity_limited"
            self._attempts[key] = {"subject": subject_key, "source_time": source_time, "created": self.clock(),
                                   "state": "generating", "entry_id": uuid4().hex, "revision": 1,
                                   "text": None, "reason": None, "usage": None}
            return "claimed"

    def read(self, key: str) -> dict | None:
        with self._lock:
            row = self._attempts.get(key)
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
                result["usage"] = dict(row["usage"])
            return result

    def finish(self, key: str, *, text: str | None = None, reason: str | None = None, usage: dict | None = None):
        state = "unavailable" if reason else ("ready" if text else "none")
        with self._lock:
            row = self._attempts.get(key)
            if row is not None and row["state"] == "generating":
                row.update(state=state, text=text, reason=reason or (None if text else "no_useful_suggestion"),
                           usage=dict(usage) if usage else None)
            holders = sorted((row for row in self._attempts.values() if row["text"] is not None),
                             key=lambda row: row["created"], reverse=True)
            for row in holders[self.payload_limit:]:
                row["text"] = None

    def dismiss(self, key: str, entry_id: str, revision: int):
        with self._lock:
            row = self._attempts.get(key)
            if row is None or row["entry_id"] != entry_id or row["revision"] != revision:
                raise SuggestionRefused("stale_revision")
            row.update(state="none", text=None, reason="dismissed")

    def erase(self, subject: dict):
        subject_key = json.dumps(subject, sort_keys=True)
        with self._lock:
            for key in [key for key, row in self._attempts.items() if row["subject"] == subject_key]:
                del self._attempts[key]
