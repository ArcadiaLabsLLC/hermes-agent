"""Durable creation state for one key under a cross-process lock.

``reserved`` binds the request, planned identity and randomly allocated chat
before the first write. Instance and actor insertions journal their proposed
images under the respective row locks. A retry checks what actually landed
before advancing. ``instance_minted`` resumes the placement, ``placed`` resumes
only skills, ``done`` rereads mutable observations, and ``rolled_back`` is a
terminal refusal. Compensation uncertainty leaves the last recoverable state.
Only a request still at ``placed`` may correct its skills.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Iterator

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.agents.locations import agent_create_reservation_path
from agent_runtime.vocabulary import read_versioned_receipt
from agent_runtime.vocabulary import HarnessLockUnavailable
from agent_runtime.store import agent_create_lock
from agent_runtime.chats import client_scope as validate_client_scope

__layer__ = "stores"

_SCHEMA_VERSION = 2

STATE_RESERVED = "reserved"
STATE_INSTANCE_MINTED = "instance_minted"
#: Both writes landed; the skills phase has not run yet (plan S4/D4).
STATE_PLACED = "placed"
STATE_DONE = "done"
STATE_ROLLED_BACK = "rolled_back"

_VALID_STATES = frozenset(
    {STATE_RESERVED, STATE_INSTANCE_MINTED, STATE_PLACED, STATE_DONE, STATE_ROLLED_BACK}
)


class AgentCreateReservationError(RuntimeError):
    """A typed, fail-closed reservation failure. ``code`` is the branch point."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AgentCreateRecord:
    key_digest: str
    persona_id: str
    workspace_id: str
    created_at: str
    updated_at: str
    state: str | None = None
    persona_instance_id: str | None = None
    placement_id: str | None = None
    result: dict[str, Any] = field(default_factory=dict)
    failure: dict[str, Any] = field(default_factory=dict)
    rollback_error: str | None = None
    #: Absence means inherit. An explicitly empty override is recorded as [].
    skills: list[str] | None = None
    client_scope: str | None = None
    intent: str = ""
    artifacts: dict[str, Any] = field(default_factory=dict)

    @property
    def is_new(self) -> bool:
        """True when this key has never been seen — nothing durable exists."""

        return self.state is None


class AgentCreateReservation:
    """One reservation, held for the duration of its handler's work."""

    def __init__(self, record: AgentCreateRecord, *, replayed: bool):
        self.record = record
        #: True when the key was already on disk when the reservation opened.
        self.replayed = replayed

    @property
    def state(self) -> str | None:
        return self.record.state

    def mark_intent(self, intent: str, request: Any, *, artifacts: dict[str, Any]) -> None:
        self.record = replace(
            self.record, state=STATE_RESERVED, intent=intent, artifacts=artifacts,
            placement_id=request.placement_id or None,
            persona_instance_id=request.persona_instance_id if request.seated else None,
            skills=None if request.skills is None else list(request.skills),
        )
        _write(self.record)

    def journal(self, **artifacts: Any) -> None:
        self.record = replace(self.record, artifacts={**self.record.artifacts, **artifacts}, updated_at=_timestamp())
        _write(self.record)

    def discard_unminted(self) -> None:
        if self.state == STATE_RESERVED and "instance_hash" not in self.record.artifacts:
            agent_create_reservation_path(self.record.key_digest).unlink(missing_ok=True)

    def mark_instance_minted(
        self, *, persona_instance_id: str, placement_id: str
    ) -> AgentCreateRecord:
        """Advance only after reading the journaled instance back from the store."""

        self.record = replace(
            self.record,
            state=STATE_INSTANCE_MINTED,
            persona_instance_id=persona_instance_id,
            placement_id=placement_id,
            updated_at=_timestamp(),
        )
        _write(self.record)
        return self.record

    def mark_placed(
        self, result: dict[str, Any], *, skills: list[str]
    ) -> AgentCreateRecord:
        """Durable BEFORE the skills phase is attempted.

        Same ordering argument as :meth:`mark_instance_minted`, one phase down:
        a crash after this line resumes at the skills phase with both writes
        already accounted for, and a crash before it is answered by the
        ``instance_minted`` resume that has always existed.

        ``result`` is the full placement ack, recorded here rather than
        recomputed on resume, because it is where the create's DECISIONS live:
        the instance id it minted, the placement id it was given, the chat
        session it rooted. Those are re-read by nobody.

        What it is NOT is the reply. The office actor is mutable by drag, by
        realm pull and by ``resolve_conflict``, so the recorded ``actor``,
        ``position`` and ``revision`` are observations that expire; the resume
        arm hands them to :func:`agent_create._reply` and answers with
        the row as it IS, exactly as the ``done`` arm does. This docstring used
        to argue the opposite — "not a second read of a row anything could have
        moved since" — which is the argument for freezing precisely the three
        fields plan S7 has the launcher ADOPT into its scene and its
        ``expect_revision`` bookkeeping. Fixed in S4b.
        """

        self.record = replace(
            self.record,
            state=STATE_PLACED,
            result=dict(result),
            skills=list(skills),
            updated_at=_timestamp(),
        )
        _write(self.record)
        return self.record

    def mark_done(
        self, result: dict[str, Any], *, skills: list[str] | None = None
    ) -> AgentCreateRecord:
        """Commit the effective request, including a correction back to inheritance."""

        self.record = replace(
            self.record,
            state=STATE_DONE,
            result=dict(result),
            skills=list(skills) if skills is not None else None,
            updated_at=_timestamp(),
        )
        _write(self.record)
        return self.record

    def mark_rolled_back(self, failure: dict[str, Any]) -> AgentCreateRecord:
        self.record = replace(
            self.record,
            state=STATE_ROLLED_BACK,
            failure=dict(failure),
            updated_at=_timestamp(),
        )
        _write(self.record)
        return self.record

    def mark_rollback_failed(
        self, failure: dict[str, Any], *, rollback_error: str
    ) -> AgentCreateRecord:
        """The placement was refused AND the compensation raised.

        The state deliberately STAYS ``instance_minted``: a roster row that
        could not be retired still exists, and a replay must resume the
        placement rather than treat the whole create as never-happened.
        """

        self.record = replace(
            self.record,
            state=STATE_INSTANCE_MINTED,
            failure=dict(failure),
            rollback_error=str(rollback_error)[:400],
            updated_at=_timestamp(),
        )
        _write(self.record)
        return self.record


@contextmanager
def reserve_agent_create(
    *, idempotency_key: str, persona_id: str, workspace_id: str, client_scope: str | None = None
) -> Iterator[AgentCreateReservation]:
    """Open (or replay) the reservation for one create, under its own lock.

    The lock is keyed on the idempotency DIGEST and is taken by nothing else in
    the runtime, so although the office lock is acquired inside it (by
    ``upsert_actor``) no cycle exists: an agent-create lock is never waited on
    while an office lock is held. This is a correction to the plan's §5, which
    claims the handler holds its locks "sequentially, never nested".
    """

    owner = validate_client_scope(client_scope)
    key = str(idempotency_key or "").strip()
    if not key:
        raise AgentCreateReservationError(
            "idempotency_key_required", "idempotency_key is required"
        )
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    try:
        with agent_create_lock(digest):
            path = agent_create_reservation_path(digest)
            if path.exists():
                record = _read_create_record(path, digest=digest)
                _validate_scope(
                    record, persona_id=persona_id, workspace_id=workspace_id, client_scope=owner
                )
                yield AgentCreateReservation(record, replayed=True)
            else:
                timestamp = _timestamp()
                # NOT written yet. A brand-new key that fails validation or the
                # workspace check must leave no receipt behind, or a client
                # correcting a typo would be answered with its own stale error
                # forever. The first durable write is mark_instance_minted.
                yield AgentCreateReservation(
                    AgentCreateRecord(
                        key_digest=digest,
                        persona_id=str(persona_id),
                        workspace_id=str(workspace_id),
                        client_scope=owner,
                        created_at=timestamp,
                        updated_at=timestamp,
                    ),
                    replayed=False,
                )
    except HarnessLockUnavailable as exc:
        raise AgentCreateReservationError(
            "create_lock_unavailable",
            "another create with this idempotency key is still active; retry with the same key",
        ) from exc


def _validate_scope(
    record: AgentCreateRecord, *, persona_id: str, workspace_id: str, client_scope: str | None
) -> None:
    """A key names ONE create. Re-using it for another persona or workspace is
    a client bug and is refused rather than answered with the wrong agent."""

    if (record.persona_id == str(persona_id) and record.workspace_id == str(workspace_id)
            and record.client_scope == client_scope):
        return
    raise AgentCreateReservationError(
        "idempotency_conflict",
        "idempotency_key was already used for a different persona, workspace or client scope",
    )


def _checksum(payload: dict) -> str:
    """Detect truncated or edited receipts, including removal of an ownership image."""
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _read_create_record(path, *, digest: str) -> AgentCreateRecord:
    try:
        raw, state = read_versioned_receipt(
            path, schema_version=_SCHEMA_VERSION, valid_states=_VALID_STATES
        )
        if raw.pop("checksum", None) != _checksum(raw) or not raw.get("intent"):
            raise ValueError("Reservation proof missing or inconsistent.")
        record = AgentCreateRecord(
            key_digest=str(raw["idempotency_key_sha256"]),
            persona_id=str(raw["persona_id"]),
            workspace_id=str(raw["workspace_id"]),
            client_scope=validate_client_scope(raw.get("client_scope")),
            state=state,
            intent=raw.get("intent", ""),
            artifacts=dict(raw.get("artifacts") or {}),
            persona_instance_id=raw.get("persona_instance_id") or None,
            placement_id=raw.get("placement_id") or None,
            result=dict(raw.get("result") or {}),
            failure=dict(raw.get("failure") or {}),
            rollback_error=raw.get("rollback_error") or None,
            # ABSENT stays ``None``; a present list is taken as written,
            # including an empty one. ``raw.get("skills") or None`` would
            # collapse ``[]`` to ``None`` and turn "asked for nothing" into
            # "inherit" on every reload.
            skills=(
                [str(item) for item in raw["skills"]]
                if isinstance(raw.get("skills"), list)
                else None
            ),
            created_at=str(raw["created_at"]),
            updated_at=str(raw["updated_at"]),
        )
        if record.key_digest != digest:
            raise ValueError("key digest does not match receipt path")
        # ``workspace_id`` may be blank: an unseated create's receipt is keyed
        # without one (RT-ONE-CREATE-VERB-MAKES-AN-AGENT-WITH-OR-WITHOUT-A-WORKSPACE).
        if not all((record.persona_id, record.created_at)):
            raise ValueError("required field is blank")
        return record
    except AgentCreateReservationError:
        raise
    except Exception as exc:
        raise AgentCreateReservationError(
            "reservation_corrupt", f"agent-create reservation is unreadable: {exc}"
        ) from exc


def _write(record: AgentCreateRecord) -> None:
    payload = {
        "schema_version": _SCHEMA_VERSION,
        "idempotency_key_sha256": record.key_digest,
        "persona_id": record.persona_id,
        "workspace_id": record.workspace_id,
        **({"client_scope": record.client_scope} if record.client_scope is not None else {}),
        "state": record.state,
        "intent": record.intent,
        "artifacts": record.artifacts,
        "persona_instance_id": record.persona_instance_id,
        "placement_id": record.placement_id,
        "result": record.result,
        "failure": record.failure,
        "rollback_error": record.rollback_error,
        # Absence denotes inheritance. An explicit [] disables inherited skills.
        **({"skills": list(record.skills)} if record.skills is not None else {}),
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }
    atomic_json_write(
        agent_create_reservation_path(record.key_digest),
        {**payload, "checksum": _checksum(payload)},
        indent=2,
        sort_keys=True,
    )


def _timestamp() -> str:
    return now().isoformat().replace("+00:00", "Z")
