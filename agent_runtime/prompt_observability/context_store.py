"""The persisted per-lane observability rows, their index and retention.

Separate because it owns one store: ``persist_context_row`` is the only writer
of the per-lane index (program rule 13). The skills-catalog writer is INJECTED
into it (``store_catalog``) rather than imported, so the catalog module can read
this store's rows without an import cycle; the public composition is
``catalog_store.persist_prompt_observability_context``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


from agent_runtime.prompt_observability.locations import prompt_observability_dir, prompt_observability_archive_dir, prompt_observability_index_path
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from .context_budget import _budget_amounts

__layer__ = "stores"
__all__ = [
    "_context_row_key",
    "_filter_live_chat_contexts",
    "_merge_latest_contexts",
    "chat_context_fill",
    "load_chat_latest_context_row",
    "load_latest_prompt_observability_contexts",
    "load_live_prompt_observability_contexts",
    "load_persisted_context_row",
]


# --------------------------------------------------------------------------- #
# C1/C2 record-once store (2026-07-17, console-chat plan stages C1+C2).
#
# C1 — the persisted per-turn RECORD carries one copy of each fact: the two
# byte-identical alias key-pairs (57.8% of every pre-C1 file) are gone from the
# built row, and the two canonical skill lists leave the row as content-hash
# refs into a persist-time catalog store. ``final_model_input`` STAYS in the
# row, compact (operator ruling 2026-07-17 §7.2). Writes are compact JSON.
#
# C2 — the live dir is bounded and reads are roster-keyed: the persist
# chokepoint (ONE owner) maintains a latest-pointer index mapping
# (persona_instance_id, session_id) -> newest context ids and enforces per-lane
# retention (newest K live; older rows MOVE to the archive dir —
# archive-never-delete, accounted via ``archived_count``). The frame build
# resolves the live roster's lanes through the index and reads exactly those
# rows; an absent/corrupt index reads as no rows and a dangling pointer as
# that lane's absence, both with typed accounting. The READ path never writes —
# the heal happens at the next persist (emit-path projections are READ-ONLY).
# --------------------------------------------------------------------------- #

def _metered(row: dict) -> bool:
    total, _ = _budget_amounts(row)
    return total["state"] == "measured"


def _lane_key_for_row(row: dict[str, Any]) -> tuple[str, str]:
    """The (instance, session) retention/index lane a persisted row belongs to."""

    return (
        safe_assignment_token(row.get("persona_instance_id")) or "",
        safe_assignment_text(row.get("session_id"), limit=200) or "",
    )


def _load_prompt_observability_index() -> dict[str, Any] | None:
    """The latest-pointer index, or ``None`` when absent/corrupt.

    ``None`` reads as no rows (never a glob), and the next persist rebuilds the
    index (its one owner). Never raises."""

    path = prompt_observability_index_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return None
    return data


def load_live_prompt_observability_contexts(
    *,
    built_keys: set[tuple[str, str, str]],
    live_instance_ids: set[str],
    live_session_ids: set[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Roster-keyed frame read (C2): read EXACTLY the live lanes' newest rows.

    Resolves the live roster's (instance, session) lanes through the
    latest-pointer index and reads one file per live lane. An absent/corrupt
    index reads as no rows and a pointer at a missing/corrupt file as that
    lane's absence, each typed in the returned receipt — and this READ path
    never writes (the heal happens at the next persist, the index's one owner).

    Returns ``(rows, receipt)`` — rows newest-first, receipt = {index_status,
    files_read, index_misses, stale_lanes, archived_count}."""

    receipt: dict[str, Any] = {
        "index_status": "hit",
        "files_read": 0,
        "index_misses": 0,
        "stale_lanes": 0,
        "archived_count": 0,
    }
    index = _load_prompt_observability_index()
    if index is None:
        receipt["index_status"] = "absent_or_corrupt"
        return [], receipt
    receipt["archived_count"] = int(index.get("archived_count") or 0)
    root = prompt_observability_dir()
    targets: list[Path] = []
    for entry in index.get("entries", []):
        if not isinstance(entry, dict):
            continue
        instance_id = safe_assignment_token(entry.get("instance_id")) or ""
        session_id = safe_assignment_text(entry.get("session_id"), limit=200) or ""
        persona_id = safe_assignment_token(entry.get("persona_id")) or ""
        is_live = _context_identity_is_live(
            key=(instance_id, session_id, persona_id),
            built_keys=built_keys,
            live_instance_ids=live_instance_ids,
            live_session_ids=live_session_ids,
        )
        if not is_live:
            # Counted, never silently skipped: these lanes' rows stay on disk
            # and feed the frame's ``chat_contexts_ref`` eviction accounting.
            receipt["stale_lanes"] += 1
            continue
        newest = next(
            (
                token
                for token in (
                    safe_assignment_token(item) for item in entry.get("context_ids", [])
                )
                if token
            ),
            None,
        )
        if newest:
            targets.append(root / f"{newest}.json")
    loaded: list[tuple[float, str, dict[str, Any]]] = []
    for path in targets:
        try:
            mtime = path.stat().st_mtime
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            receipt["index_misses"] += 1
            continue
        receipt["files_read"] += 1
        if isinstance(data, dict) and safe_assignment_token(data.get("context_id")):
            loaded.append((mtime, path.name, data))
    if receipt["index_misses"]:
        # A pointer aimed at a deleted/corrupt file: typed miss, that lane reads
        # as absent. The next persist heals the pointer.
        receipt["index_status"] = "miss"
    # Newest-first with the file name as a stable tiebreak.
    loaded.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in loaded], receipt


def load_persisted_context_row(context_id: str) -> dict[str, Any] | None:
    """One persisted observability row by id — live dir first, then the C2
    archive. Archive-never-delete means retention MOVES rows; the fetch lane
    (``harness prompt-context show``) must keep resolving them. Honest ``None``
    on absence/corruption, never a fabricated row."""

    token = safe_assignment_token(context_id)
    if not token:
        return None
    for root in (prompt_observability_dir(), prompt_observability_archive_dir()):
        path = root / f"{token}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None


def load_chat_latest_context_row(persona_instance_id: str, session_id: str) -> dict[str, Any] | None:
    """One chat's newest persisted observability row, through the latest-pointer index.

    The chat is the index's lane, ``(persona_instance_id, session_id)``; both are
    required, so another persona's chat (the same ``session_id`` under a different
    instance) is a different lane and answers ``None``. The lane's ids are tried
    newest-first and a row is returned only when it names that same lane. An absent
    or corrupt index is an honest ``None`` (no glob: the next persist rebuilds the
    index, its one owner); this read never writes."""

    lane = (safe_assignment_token(persona_instance_id) or "",
            safe_assignment_text(session_id, limit=200) or "")
    if not all(lane):
        return None
    index = _load_prompt_observability_index()
    entries = index.get("entries", []) if index is not None else []
    entry = next((candidate for candidate in entries if isinstance(candidate, dict) and (
        str(candidate.get("instance_id") or ""), str(candidate.get("session_id") or "")) == lane), None)
    if entry is None:
        return None
    for context_id in entry.get("context_ids", []):
        row = load_persisted_context_row(str(context_id or ""))
        if row is not None and _lane_key_for_row(row) == lane:
            return row
    return None


def chat_context_fill(persona_instance_id: str, session_id: str) -> dict[str, int] | None:
    """How full one chat's context is: ``context_used`` / ``context_max`` off its newest row.

    The one figure for it: the row's ``context_budget`` (``used_tokens`` of
    ``window_tokens``), the budget Details draws from ``runtime.prompt_context.chat``.
    ``None`` until the chat has a row with a positive window; only the two counts."""

    row = load_chat_latest_context_row(persona_instance_id, session_id)
    budget = row.get("context_budget") if row is not None else None
    if not isinstance(budget, dict):
        return None
    used, window = budget.get("used_tokens"), budget.get("window_tokens")
    if not all(type(value) is int for value in (used, window)) or used < 0 or window <= 0:
        return None
    return {"context_used": used, "context_max": window}


def load_latest_prompt_observability_contexts(*, admits=None) -> list[dict[str, Any]]:
    root = prompt_observability_dir()
    if not root.exists():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json"), key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True):
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            continue
        try:
            import json

            data = json.loads(raw)
        except Exception:
            continue
        if isinstance(data, dict) and safe_assignment_token(data.get("context_id")):
            if admits is not None and not admits(data.get("session_id")):
                continue
            rows.append(data)
        if len(rows) >= 50:
            break
    return rows


def _context_row_key(item: dict[str, Any]) -> tuple[str, str, str]:
    """The (instance, session, persona) identity a chat-context row folds on."""

    return (
        safe_assignment_token(item.get("persona_instance_id")) or "",
        safe_assignment_text(item.get("session_id"), limit=200) or "",
        safe_assignment_token(item.get("persona_id")) or "",
    )


def _filter_live_chat_contexts(
    chat_contexts: list[dict[str, Any]],
    *,
    built_keys: set[tuple[str, str, str]],
    live_instance_ids: set[str],
    live_session_ids: set[str],
) -> tuple[list[dict[str, Any]], int]:
    """Keep only chat-context rows tied to a LIVE persona instance's current
    session (S8); return ``(kept, evicted_count)``.

    A row is live when it was freshly BUILT this frame for a roster instance
    (``built_keys``) OR its persona_instance_id / session_id resolves to a live
    instance. Purely-historical/stale rows (a departed instance, a closed
    session) are evicted from the frame — their persisted files stay on disk and
    the Context peek, which only ever selects a LIVE roster agent, never requests
    them (so the eviction is honest, never a fake-empty)."""

    kept: list[dict[str, Any]] = []
    evicted = 0
    for row in chat_contexts:
        if not isinstance(row, dict):
            kept.append(row)
            continue
        key = _context_row_key(row)
        safe_assignment_token(row.get("persona_instance_id"))
        safe_assignment_text(row.get("session_id"), limit=200)
        is_live = _context_identity_is_live(
            key=key,
            built_keys=built_keys,
            live_instance_ids=live_instance_ids,
            live_session_ids=live_session_ids,
        )
        if is_live:
            kept.append(row)
        else:
            evicted += 1
    return kept, evicted


def _context_identity_is_live(
    *,
    key: tuple[str, str, str],
    built_keys: set[tuple[str, str, str]],
    live_instance_ids: set[str],
    live_session_ids: set[str],
) -> bool:
    """Resolve a persisted context against the current-session roster.

    A long-lived persona instance can accumulate many historical sessions.
    Instance identity alone therefore cannot make a row live: freshly built
    keys are the authority for that instance's current session. Session-only
    legacy rows remain supported when their session is current.
    """

    if key in built_keys:
        return True
    instance_id, session_id, _persona_id = key
    if instance_id:
        current_sessions = {
            built_session
            for built_instance, built_session, _ in built_keys
            if built_instance == instance_id
        }
        if current_sessions:
            return session_id in current_sessions
        return instance_id in live_instance_ids and not session_id
    return bool(session_id and session_id in live_session_ids)


def _merge_latest_contexts(
    contexts: list[dict[str, Any]],
    *,
    disk_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge persisted rows (newest-first) over the freshly built contexts.

    ``disk_rows`` are the C2 roster-keyed loader's rows, exactly the live
    lanes'."""

    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    key_for = _context_row_key

    for item in disk_rows:
        key = key_for(item)
        if key in seen:
            continue
        item.pop("capture_order", None)
        item.pop("capture_revision", None)
        merged.append(item)
        seen.add(key)
    for item in contexts:
        key = key_for(item)
        if key in seen:
            continue
        merged.append(item)
        seen.add(key)
    return merged
