"""The helpers every agent_chat handler shares: the refusal reply, the scope switch, the persona token, the chat-lane membership test, the limit clamp."""

from __future__ import annotations

import json
import os

from agent_runtime.vocabulary import session_belongs_to_chat_lane

__layer__ = "lanes"


def refusal_json(error: str, **extra) -> str:
    return json.dumps({"ok": False, "error": error, **extra})


def _instance_handle(value) -> str | None:
    """The ``personainst_*`` handle *value* names, spelled clean, or ``None`` for a bare persona id.

    A persona can run more than one live instance, so a handle in a persona slot TARGETS THAT
    INSTANCE: it is forwarded as the instance id rather than collapsed to the persona's canonical
    channel. The ONE judge and the ONE spelling a handle is forwarded in, for every agent_chat door
    (send, addressing, threads): ``safe_assignment_token`` (it drops the "@" a model writes, as in
    "@personainst_…"). Judging the cleaned token but forwarding the raw one made "@…" the dispatch
    row's owner key, and Running now read the handle instead of the agent's name (row
    MC-RUNNING-NOW-AN-AGENT-REQUEST-NAMES-ITS-TARGET-BY-A-RAW-HANDLE); the thread read missed the
    agent's thread the same way (review w1118a.64 D9, which folded the separate yes/no judge
    ``_looks_like_instance_handle`` into this value, so the two cannot drift).
    """
    from agent_runtime.vocabulary import safe_assignment_token

    handle = safe_assignment_token(value)
    return handle if handle.startswith("personainst_") else None


#: The ``HERMES_AGENT_CHAT_SCOPE`` value that disables every agent_chat tool.
SCOPE_OFF = "off"


def scope_off() -> bool:
    """Is the agent-chat lane switched off on this runtime? The ONE reader of
    ``HERMES_AGENT_CHAT_SCOPE`` — the send lane and the three read tools ask it."""
    return (os.environ.get("HERMES_AGENT_CHAT_SCOPE") or "open").strip().lower() == SCOPE_OFF


def _canonical_persona_token(value) -> str:
    from agent_runtime.vocabulary import safe_assignment_token

    return safe_assignment_token(value)


def _bounded_limit(value, *, default: int = 20) -> int:
    """``value`` as an int, or *default*. Never raises, never a string."""

    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _chat_lane_session_ids(target) -> list:
    """Every session in the caller's chat lane with *target*, newest last.

    Derived from the SAME history projection ``agent_chat_threads`` reads and
    filtered through the SAME ``session_belongs_to_chat_lane`` guard, so
    ``all_threads`` can never widen the scope beyond what a single-thread
    request would allow — it only saves the caller from guessing which
    task-scoped thread a dispatch opened.
    """

    from agent_runtime.chats import persona_chat_history_summary

    found: list[str] = []
    try:
        rows = persona_chat_history_summary(persona_instances=target.store.list_all())
    except Exception:  # pragma: no cover - a projection glitch must not blank the answer
        rows = []
    for row in rows or []:
        candidate = str((row or {}).get("session_id") or "")
        if not candidate or candidate in found:
            continue
        if session_belongs_to_chat_lane(
            candidate, handle=target.handle, default_session=target.default_session
        ):
            found.append(candidate)
    if target.default_session and target.default_session not in found:
        found.append(target.default_session)
    return found
