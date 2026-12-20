"""The decode of one stored instance row, and whole-roster reads that must say what they could not read: the scan results
(``PersonaInstanceScan``), the typed refusal an arm
spends when rows are unreadable, the process-wide unreadable-row ledger, and the
session-presence probe the chat-binding repair reads.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import json
from pathlib import Path
from typing import Any, NamedTuple

from agent_runtime.agents.locations import persona_instance_path
from agent_runtime.vocabulary import PersonaInstance, from_jsonable, stored_instance_body
from agent_runtime.agents.identity.persona_assignments.vocabulary import PERSONA_ROWS_UNREADABLE

__layer__ = "stores"

__all__ = [
    "PersonaInstanceScan",
    "decode_stored_instance",
    "read_instance_row",
    "PersonaScanRefusal",
    "_session_presence_probe",
]


def decode_stored_instance(raw: dict[str, Any]) -> PersonaInstance:
    """THE decode of one stored row; ``get`` and ``scan_all`` both go through it."""
    # A row written by an edition that stored the Project spelling (RT-WS-RECALL-RENAME-S2-FIELD).
    return from_jsonable(PersonaInstance, stored_instance_body(raw))


def read_instance_row(path: Path) -> PersonaInstance:
    """Decode a live or archived file. A misfiled row cannot vouch for either identity."""
    row = decode_stored_instance(json.loads(path.read_text(encoding="utf-8")))
    if not row.id or not row.persona_id or path.name != persona_instance_path(row.id).name:
        raise ValueError("Incomplete or mismatched instance identity")
    return row


class PersonaInstanceScan(NamedTuple):
    """What a persona-instance scan FOUND, beside what it could not read.

    The second field is the whole point, and it is the same law
    :class:`~.office_store.ActorScan` states one subsystem over: the two facts
    have to travel TOGETHER, because any seam that carries only the rows
    re-opens the hole at that seam.

    ``PersonaInstanceStore.list_all`` has always skipped a file it could not
    decode and returned the rest, so every reader downstream received a SHORTER
    world that described itself as complete. For a projection that is a wrong
    number. For the arms that DECIDE on it, it is a delete: the steering repair
    computes ``live_ids`` from this list and strips every child edge pointing at
    a row that is merely unreadable, and the retire path's backlink release
    claims to have released EVERY child while never having seen one of them.
    """

    instances: list[PersonaInstance]
    #: How many ``*.json`` rows in the instances directory existed and did not
    #: decode. NEVER folded into ``instances`` and never silently zero.
    unreadable: int


class PersonaScanRefusal(NamedTuple):
    """One persona-lane arm refusing rather than deciding on a short list.

    Returned (never raised) by the REPORT-shaped arms — the repair sweeps, whose
    contract is already "here is what I did and what I held". The raising arms
    carry the same fact as a typed error instead; both spell the reason with
    :data:`PERSONA_ROWS_UNREADABLE`, minted below, so the operator reads one
    word for one condition however it reached them.
    """

    scope: str
    unreadable: int
    reason: str = PERSONA_ROWS_UNREADABLE

    @classmethod
    def for_scan(cls, scope: str, unreadable: int) -> PersonaScanRefusal | None:
        """THE mint. ``None`` means the world was fully readable — so an arm can
        neither report a refusal it did not earn nor default-construct one that
        swallows the count."""

        if not unreadable:
            return None
        return cls(scope=scope, unreadable=int(unreadable))

    def as_dict(self) -> dict[str, Any]:
        return {"scope": self.scope, "reason": self.reason, "unreadable": self.unreadable}


def _session_presence_probe(readers, session_db: Any | None = None) -> tuple[Any | None, str | None]:
    """Return ``(probe, skip_reason)`` for chat-session existence checks.

    The probe answers ``"present" | "absent" | "unknown"`` — tri-state on
    purpose. ``get_session`` swallowing an error and returning ``None`` would
    make an unreadable database indistinguishable from a deleted chat, and a
    repair built on that would reap live pointers on a transient failure.

    Three preconditions must hold before ANY binding may be called stale, and
    all fail closed (probe ``None`` + a typed skip reason):

    * when the database is self-resolved, the head home must be EXPLICITLY
      named by this process — relay context or ``HERMES_HEAD_HOME``
      (``head_home_not_authoritative``). ``chat_session_scope`` otherwise falls
      back to the shared runtime root's recorded head pointer and, failing
      that, to the ambient ``HERMES_HOME``; both are fine for reading or
      minting a transcript and neither may decide that a live binding is
      stale. Without that rule a maintenance verb run under a profile home
      probes that profile's database and reads every operator chat as absent —
      a POPULATED wrong database sails straight past the empty-DB guard (live
      2026-07-25: a reconcile under the alice profile home cleared 10 live
      chat bindings on a false ``session_missing_from_session_db`` verdict).
      A caller that passes ``session_db`` explicitly owns its own routing;
    * a database must resolve at all (``session_db_unavailable``);
    * it must positively enumerate at least one session (``session_db_empty``).
      A zero-row database is indistinguishable from a fresh or misrouted
      ``HERMES_HOME``, and "the home moved" must never present as "every chat
      was deleted".
    """

    db = session_db
    if db is None:
        try:
            from agent_runtime.chats import (
                chat_session_db_read_scope,
                chat_session_store_exists,
                resolve_process_chat_scope,
            )

            # DESTRUCTIVE posture: a head RECORDED for the shared runtime root
            # is enough to read or mint a transcript, and deliberately NOT
            # enough to clear a live binding. This lane still requires that THIS
            # process named the head — byte-identical to the shipped 8c3942a21
            # guard. The acquisition itself is ``chat_session_scope``'s one
            # opener — the owner every history read goes through — so there is
            # still exactly one.
            # A PROCESS question — "did this process name a head" — not a
            # per-conversation one, so it resolves on the process ladder.
            if not resolve_process_chat_scope().explicitly_named:
                return None, "head_home_not_authoritative"
            db = readers.enter_context(chat_session_db_read_scope())
            # A READ never creates the store; an ABSENT one holds no session,
            # so it takes the empty-store refusal below, not "unavailable".
            if db is None and not chat_session_store_exists():
                return None, "session_db_empty"
        except Exception:
            db = None
    if db is None:
        return None, "session_db_unavailable"
    try:
        from persistence.conversation.sessions import SessionQuery, SessionWindow

        sample = db.sessions.list_sessions(SessionQuery(include_archived=True), SessionWindow(limit=1))
    except Exception:
        return None, "session_db_unavailable"
    if not sample:
        return None, "session_db_empty"

    def probe(session_id: str) -> str:
        try:
            row = session_record_row(db, session_id)
        except Exception:
            return "unknown"
        return "present" if row else "absent"

    return probe, None
