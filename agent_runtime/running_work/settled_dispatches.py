"""An account's settled agent requests (dispatches) since a revision, lean: what Eternia's completion alert needs.

Row RT-PKG-ETERNIA-READS-AN-ACCOUNTS-SETTLED-DISPATCHES-WITH-ONE-CALL-NOT-THE-FRAME. A settled dispatch reached
Eternia only as the ``dispatch_deliveries`` an operator channel row carries in the snapshot frame, so its
banner rose only once Mission Control had been opened. ``runtime.work.dispatches.settled`` answers with this
module, so Eternia's running-work service can poll it whichever page is open.

* **One owner.** The rows are the dispatch store's (``dispatch_store.settled_dispatches``: ended, delivery
  not dropped, newest first); nothing is recomputed but the sender agent.
* **Lean.** Each row is ``{dispatch_id, persona_instance_id, session_id, state, notify_operator,
  completed_at}``: the dispatch, the agent that SENT it (by its chat's owner) and that chat, how it ended
  (``completed`` / ``error`` / ``cancelled`` / ``unknown``) and whether the sender asked to tell the operator.
* **Scoped.** ``persona_instance_id`` answers that sender's rows (the :data:`SCOPED_LIMIT` newest);
  unscoped, the :data:`UNSCOPED_RECENT` newest of every agent's.
* **Since a revision.** ``revision`` is the newest row's cursor (``<completed_at>:<dispatch_id>``, null when
  none settled yet); sent back as ``since_revision`` it answers only the rows that settled after it, up to
  :data:`SCOPED_LIMIT`. Nothing since: ``rows: []`` and the same revision.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"

__all__ = ["SCOPED_LIMIT", "UNSCOPED_RECENT", "parse_revision", "read_settled_dispatches"]

#: How many rows an unscoped read answers (owner 2026-12-03: a random pull answers the 5 most recent).
UNSCOPED_RECENT = 5
#: How many rows one agent's read answers at most.
SCOPED_LIMIT = 50
#: How many settled rows the store is asked for before the sender scope is applied.
_STORE_WINDOW = 200


def _cursor(row: dict[str, Any]) -> tuple[float, str]:
    completed = row.get("completed_at")
    return (float(completed) if isinstance(completed, (int, float)) else 0.0, str(row.get("dispatch_id") or ""))


def _revision(cursor: tuple[float, str]) -> str:
    return f"{cursor[0]:.6f}:{cursor[1]}"


def parse_revision(text: str) -> tuple[float, str] | None:
    """A revision this module wrote, as its cursor; ``None`` for anything else."""

    stamp, sep, dispatch_id = str(text).partition(":")
    try:
        return (float(stamp), dispatch_id) if sep else None
    except ValueError:
        return None


def _senders() -> dict[str, str]:
    """Each offered agent's bound chat root -> its canonical id (a chat whose id names no owner)."""

    from agent_runtime.persona_assignments.identity_lookup import instances_by_identity
    from agent_runtime.persona_assignments.roster import offered_persona_instances

    return {str(instance.session_id): agent_id for agent_id, instance in instances_by_identity(offered_persona_instances())
            if getattr(instance, "session_id", None)}


def read_settled_dispatches(*, persona_instance_id: str | None = None,
                            since: tuple[float, str] | None = None) -> dict[str, Any]:
    """``{rows, revision}``: the settled dispatches (newest first) of one sender, or the newest of all."""

    from agent_runtime import dispatch_store
    from agent_runtime.persona_assignments.identity import chat_session_owner_instance_id

    # A second's margin: the revision's stamp is rounded, so the cursor below is the one cut.
    records = dispatch_store.settled_dispatches(since=since[0] - 1.0 if since else 0.0, limit=_STORE_WINDOW)
    bound: dict[str, str] | None = None
    rows: list[dict[str, Any]] = []
    for record in records:
        # MUTATION: drop this and test_an_agents_settled_dispatches_are_its_own_since_a_revision reddens.
        if since is not None and _cursor(record) <= since:
            continue
        session_id = str(record.get("sender_session_id") or "")
        sender = chat_session_owner_instance_id(session_id)
        if sender is None and session_id:
            bound = _senders() if bound is None else bound
            sender = bound.get(session_id)
        # MUTATION: drop the sender test and test_an_agents_settled_dispatches_are_its_own_since_a_revision reddens.
        if persona_instance_id is not None and sender != persona_instance_id:
            continue
        rows.append({"dispatch_id": record.get("dispatch_id"), "persona_instance_id": sender,
                     "session_id": session_id or None, "state": record.get("state"),
                     "notify_operator": bool(record.get("notify_operator")), "completed_at": record.get("completed_at")})
    rows = rows[:SCOPED_LIMIT if persona_instance_id is not None or since is not None else UNSCOPED_RECENT]
    newest = max((_cursor(row) for row in rows), default=since)
    return {"rows": rows, "revision": _revision(newest) if newest is not None else None}
