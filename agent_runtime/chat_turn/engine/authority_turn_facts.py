"""What a persona's turn on upstream's session authority leaves beside its history rows: one append-only line
per turn in ``<profile_home>/turn_facts/<session_id>.jsonl``, written once when the policy door
(:mod:`.authority_policy`) closes the turn, and sent live as ``plugin.eternia-harness.turn.facts`` on the
session's own replayable stream, before the gateway publishes ``message.complete``.

A line joins its history row on ``display_metadata.submission_id``. A turn that merged several of the
person's queued messages lists them all in ``submission_ids``. A line holds:

- ``origin``: who sent the turn (``kind`` from the submission id's prefix, ``ref`` after it, and ``sender``,
  the admission's author). A relayed agent request is ``agent``; a delivered agent result is ``delivery``,
  its ``ref`` the dispatch id.
- ``run_budget``: the run's budget accounting (:func:`.run_budget.safe_accounting_block`), its trip
  included; None when the turn ran under no budget.
- ``checkpoint``: the wall checkpoint's summary when it engaged, else None.
- ``notices``: the harness notices steered into the turn (``code``, ``title``, ``text``).

It is a fact log, not state: nothing reads it to decide what runs. The ``turn_facts`` RPC reads it back for a
reload; the plugin's ``on_session_delete`` removes it with its chat (an archived chat keeps it).
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["forget_turn_facts", "read_turn_facts", "record_turn_facts"]

logger = logging.getLogger(__name__)

#: A session id names a file here: nothing that could leave the folder.
_SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")
#: The sender kind a submission id's prefix names; any other id is the person's own message.
_ORIGINS = {"work": "work", "sched": "schedule", "run": "run", "dispatch": "agent", "delivery": "delivery",
            "msg": "messaging", "lens": "lens", "discussion": "discussion"}
_FACTS_EVENT = "turn.facts"
#: The agent attribute the turn's steered notices wait on, the latest per code: the one
#: ``agent_runtime.chats.steer_runtime_notice`` writes.
_NOTICES_ATTR = "_turn_runtime_notices"


def record_turn_facts(ctx: Any, turn: Any, notice: dict[str, str] | None = None) -> dict[str, Any] | None:
    """Append the turn's line and send it to the chat's viewers; the line, or None when the turn names no
    submission. ``turn`` is the policy's ``OperatorTurn``, None when the policy refused the turn before composing
    one, with the ``notice`` that says why. Never raises: a fact log never fails the turn it describes."""

    try:
        return _append_turn_line(ctx, turn, notice)
    except Exception:
        logger.warning("turn facts for session %s not recorded", getattr(ctx, "session_id", ""), exc_info=True)
        return None


def _append_turn_line(ctx: Any, turn: Any, notice: dict[str, str] | None) -> dict[str, Any] | None:
    from hermes_cli.plugin_events import emit_plugin_session_event

    from agent_runtime.runtime_config import PLUGIN_ID

    from agent_runtime.chat_turn.engine.run_budget import safe_accounting_block

    session_id = str(ctx.session_id or "")
    metadata = ctx.persist_user_display_metadata or {}
    ids = [str(i) for i in (metadata.get("submission_ids") or [metadata.get("submission_id")]) if i]
    path = _facts_path(session_id)
    if path is None or not ids:
        return None
    checkpoint = getattr(turn, "wall_checkpoint", None)
    accounting = turn.ledger.accounting() if turn is not None else {"budgets": []}
    line = {
        "v": 1, "session_id": session_id, "submission_id": ids[0], "submission_ids": ids, "origin": _origin(ids[0]),
        "run_budget": safe_accounting_block(accounting) if accounting["budgets"] else None,
        "checkpoint": checkpoint.summary() if checkpoint is not None and checkpoint.engaged else None,
        "notices": [*_take_notices(getattr(turn, "agent", None)), *([notice] if notice else [])],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(line, ensure_ascii=False, allow_nan=False) + "\n")
    emit_plugin_session_event(PLUGIN_ID, session_id, _FACTS_EVENT, line)
    return line


def _take_notices(agent: Any) -> list[dict[str, str]]:
    kept = getattr(agent, _NOTICES_ATTR, None) or {}
    if kept:
        setattr(agent, _NOTICES_ATTR, {})
    return list(kept.values())


def _origin(submission_id: str) -> dict[str, Any]:
    from gateway.session_ingress import admission_author

    prefix, _, ref = submission_id.partition(":")
    kind = _ORIGINS.get(prefix) if ref else None
    origin: dict[str, Any] = {"kind": kind or "user", "ref": ref if kind else submission_id}
    author = admission_author.get()
    if isinstance(author, dict) and (author.get("id") or author.get("name")):
        origin["sender"] = {"id": author.get("id"), "name": author.get("name")}
    return origin


def read_turn_facts(session_id: str, submission_ids: Any = None) -> list[dict[str, Any]]:
    """The chat's lines in the order written; only those naming one of ``submission_ids`` when given."""

    path = _facts_path(str(session_id or ""))
    if path is None or not path.is_file():
        return []
    wanted = {str(i) for i in submission_ids} if isinstance(submission_ids, (list, tuple)) else None
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue  # a line cut by a crash mid-write
        if isinstance(line, dict) and (wanted is None or wanted & set(line.get("submission_ids") or ())):
            lines.append(line)
    return lines


def forget_turn_facts(session_id: str = "", deleted_ids: Any = None, reason: str = "", **_hook: Any) -> None:
    """``on_session_delete``: the deleted chats' facts go with them. An archive fires the same event and keeps them:
    the chat comes back."""

    if reason == "archive":
        return
    for sid in deleted_ids if isinstance(deleted_ids, (list, tuple)) else [session_id]:
        path = _facts_path(str(sid or ""))
        if path is not None:
            path.unlink(missing_ok=True)


def _facts_path(session_id: str) -> Path | None:
    from hermes_constants import get_hermes_home

    if not _SESSION_ID.fullmatch(session_id) or ".." in session_id:
        return None
    return Path(get_hermes_home()) / "turn_facts" / f"{session_id}.jsonl"
