"""One receipt per create or place key: what was asked, which chat its seat starts on, then the answer.

It is written before the first store write and once more with the answer, so one press never makes two agents: the
same key waits for the lock, is refused when it asks for something else, is answered with the recorded answer, or
makes only what is still missing. What was made is read from the stores, never kept here.

A placement also names the key that took it, so another request cannot step into a half-made seat.

A receipt of another shape is ignored. The sequence then refuses a seat or an agent that already stands
(``gates.refuse_standing``), so ignoring one never makes a second agent for one that exists.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager, nullcontext
from typing import Any, Iterator

from utils import atomic_json_write

from agent_runtime.agents.locations import agent_create_reservation_path, identity_data_path
from agent_runtime.vocabulary import HarnessLockUnavailable, now_iso_micro, read_json
from agent_runtime.store import agent_create_lock

__layer__ = "stores"

_SCHEMA_VERSION = 3


class AgentCreateReservationError(RuntimeError):
    """A typed, fail-closed reservation failure. ``code`` is the branch point."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def digest_of(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _claim_path(instance_id: str):
    return identity_data_path("placements", digest_of(instance_id.casefold()))


class AgentCreateReservation:
    """The receipt of one key, held under the key's lock. ``record`` is ``None`` until :meth:`open`."""

    def __init__(self, key: str) -> None:
        self.key = key
        self.path = agent_create_reservation_path(key)
        self.record: dict[str, Any] | None = self._read()

    def _read(self) -> dict[str, Any] | None:
        if not self.path.exists():
            return None
        try:
            raw = read_json(self.path)
            if raw.get("schema_version") != _SCHEMA_VERSION:
                return None
            if raw["key"] != self.key or not raw["intent"]:
                raise ValueError("the receipt names no request, or another key")
            return raw
        except Exception as exc:
            raise AgentCreateReservationError(
                "reservation_corrupt", f"agent-create reservation is unreadable: {exc}"
            ) from exc

    @property
    def result(self) -> dict[str, Any] | None:
        """The recorded answer, once the request was answered."""

        return self.record and self.record["result"]

    def claimed_by_another(self, instance_id: str) -> bool:
        path = _claim_path(instance_id)
        return path.exists() and read_json(path).get("key") != self.key

    def open(self, *, intent: str, instance_id: str | None, session_id: str | None) -> None:
        """Record the request before anything is made for it."""

        if instance_id:
            atomic_json_write(_claim_path(instance_id), {"key": self.key})
        self._write({
            "schema_version": _SCHEMA_VERSION, "key": self.key, "intent": intent, "persona_instance_id": instance_id,
            "session_id": session_id, "result": None, "created_at": now_iso_micro(),
        })

    def finish(self, result: dict[str, Any]) -> None:
        self._write({**self.record, "result": result})

    def discard(self) -> None:
        """Forget a request that made nothing, so the same press can be tried again."""

        if self.record is None:
            return
        if self.record["persona_instance_id"]:
            _claim_path(self.record["persona_instance_id"]).unlink(missing_ok=True)
        self.path.unlink(missing_ok=True)

    def _write(self, record: dict[str, Any]) -> None:
        self.record = {**record, "updated_at": now_iso_micro()}
        atomic_json_write(self.path, self.record, indent=2, sort_keys=True)


@contextmanager
def reserve_agent_create(idempotency_key: str) -> Iterator[AgentCreateReservation]:
    """The key's receipt, under the key's lock.

    The placement, office and instance locks are taken inside it, in that order; nothing waits for this one while
    holding one of those.
    """

    key = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
    try:
        with agent_create_lock(key):
            yield AgentCreateReservation(key)
    except HarnessLockUnavailable as exc:
        raise AgentCreateReservationError(
            "create_lock_unavailable",
            "another create with this idempotency key is still active; retry with the same key",
        ) from exc


def placement_lock(instance_id: str | None):
    """Two keys that name one placement make it one after the other. An unseated create has none."""

    return agent_create_lock("placement-" + digest_of(instance_id.casefold())) if instance_id else nullcontext()
