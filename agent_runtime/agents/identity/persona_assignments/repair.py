"""Roster repair: chat bindings whose session no longer exists in the session DB.

Functions taking the ``PersonaInstanceStore`` writer as their first argument.
"""

from __future__ import annotations

from contextlib import ExitStack

from typing import TYPE_CHECKING, Any

from agent_runtime.agents.identity.persona_assignments.chat_binding import clear_chat_session_binding
from agent_runtime.agents.identity.persona_assignments.scan import _session_presence_probe
from agent_runtime.agents.identity.persona_assignments.vocabulary import _BINDING_REPAIR_REASON
from agent_runtime.vocabulary import safe_assignment_text

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "repair_missing_chat_session_bindings",
]


def repair_missing_chat_session_bindings(
    store: PersonaInstanceStore,
    *,
    apply: bool = True,
    session_db: Any | None = None,
) -> dict[str, Any]:
    """Clear chat-session bindings whose session SessionDB no longer has.

    A persona instance can outlive its chat: the operator deletes the
    conversation through a path that does not own the instance store (the
    generic ``hermes sessions delete``, a gateway/web delete, a scrub), and
    the pointer is left dangling. The snapshot's persona-chat projection is
    READ-ONLY, so it can only hide the row and account a ``session_not_in_db``
    drop — one permanent parity anomaly per orphan, forever. This is the
    write-path repair that retires them.

    Fail-safe by construction:

    * a binding is cleared ONLY on a positive "absent" answer from a
      positively-enumerating SessionDB; an unavailable, unreadable or empty
      database repairs nothing at all (see :func:`_session_presence_probe`),
      because a blind read must never reap a live pointer;
    * an instance with a live worker/run binding is held;
    * ``apply=False`` is a pure report: no writes, no events.
    """

    with ExitStack() as readers:
        probe, skip_reason = _session_presence_probe(readers, session_db)
        if probe is None:
            return {
                "applied": False,
                "dry_run": not apply,
                "skipped": skip_reason,
                "repaired": [],
                "repaired_count": 0,
                "held": [],
                "held_count": 0,
            }

        repairs: list[dict[str, Any]] = []
        held: list[dict[str, Any]] = []
        for instance in store.list_all():
            # An empty pointer is the absence of a binding, not a session id to probe; dry-run and apply
            # read the same candidate set.
            pointers = {pointer for pointer in (safe_assignment_text(instance.default_chat_session_id, limit=200),)
                        if pointer}
            if not pointers:
                continue
            missing = sorted(session_id for session_id in pointers if probe(session_id) == "absent")
            if not missing:
                continue
            if store.turn_in_flight(instance):
                held.extend(
                    {
                        "persona_instance_id": instance.id,
                        "persona_id": instance.persona_id,
                        "session_id": session_id,
                        "reason": "active-binding",
                    }
                    for session_id in missing
                )
                continue
            for session_id in missing:
                if not apply:
                    repairs.append(
                        {
                            "persona_instance_id": instance.id,
                            "persona_id": instance.persona_id,
                            "session_id": session_id,
                            "cleared_fields": ["default_chat_session_id"],
                            "reason": _BINDING_REPAIR_REASON,
                        }
                    )
                    continue
                record = clear_chat_session_binding(
                    store,
                    instance,
                    session_id=session_id,
                    reason=_BINDING_REPAIR_REASON,
                )
                if record is not None:
                    repairs.append(record)
        return {
            "applied": bool(apply),
            "dry_run": not apply,
            "repaired": repairs,
            "repaired_count": len(repairs),
            "held": held,
            "held_count": len(held),
        }

