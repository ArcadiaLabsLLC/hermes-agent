"""The tool element's bounded scalars: the todo checklist, the plan count, the exit code and the file labels.

One-directional sanitizers: each drops what it cannot read and supplies nothing.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import has_secret_value, mask_local_paths, safe_assignment_text, strict_int

__layer__ = "policy"

__all__ = [
    "TODO_STATUSES",
    "safe_exit_code",
    "safe_file_label",
    "safe_plan_progress",
    "safe_todo_state",
    "todo_state_items",
]


# The todo checklist's caps, one set for the live ``tool.finished`` frame (``profile_runner.tool_payloads``) and
# the saved turn: a checklist row is a short line and the frame stays minimal (T7). The todo store's own caps are
# looser (MAX_TODO_CONTENT_CHARS 4000 / MAX_TODO_ITEMS 256); this is the compact operator-console copy.
_TODO_STATE_MAX_ITEMS = 64
_TODO_STATE_MAX_CONTENT = 240
_TODO_STATE_MAX_ID = 120
#: A todo item's statuses (upstream ``tools/todo_tool.py``'s); ``profile_runner.tool_payloads`` captures through it.
TODO_STATUSES = frozenset({"pending", "in_progress", "completed", "cancelled"})


def todo_state_items(todos: list[Any]) -> list[dict[str, str]]:
    """The bounded ``{id, content, status, parent?}`` checklist of a raw todo list: the one rule the live frame
    and the saved turn both apply, so live and saved stay byte-identical (it is idempotent on its own output).

    Text is whitespace-collapsed; over-cap content is marked with an ellipsis, never cut silently; an unknown
    status reads ``pending``. RT-TODO-STATE-KEEPS-STEP-PARENT: ``parent`` (the todo tool's subtask link) is kept
    only when it names ANOTHER item inside the same capped list — a parent cut off by the item cap or naming
    nothing would nest a step under a row the client never receives."""

    items: list[dict[str, str]] = []
    parents: list[str] = []
    for raw in todos[:_TODO_STATE_MAX_ITEMS]:
        if not isinstance(raw, dict):
            continue
        item_id = safe_assignment_text(raw.get("id"), limit=_TODO_STATE_MAX_ID) or "?"
        content = safe_assignment_text(raw.get("content"), limit=_TODO_STATE_MAX_CONTENT + 1) or "(no description)"
        if len(content) > _TODO_STATE_MAX_CONTENT:
            content = content[: _TODO_STATE_MAX_CONTENT - 1] + "…"
        status = str(raw.get("status") or "").strip().lower()
        if status not in TODO_STATUSES:
            status = "pending"
        items.append({"id": item_id, "content": content, "status": status})
        parents.append(safe_assignment_text(raw.get("parent"), limit=_TODO_STATE_MAX_ID))
    ids = {item["id"] for item in items}
    for item, parent in zip(items, parents):
        if parent and parent != item["id"] and parent in ids:
            item["parent"] = parent
    return items


def safe_todo_state(value: Any) -> list[dict[str, str]] | None:
    """:func:`todo_state_items` for persistence; ``None`` only when ``value`` is not a list (absent / non-todo
    element), so a non-todo element never gains the key.

    T9d: a list ``value`` — including an explicit empty one — returns a list (possibly ``[]``). The empty list is
    the cleared-checklist signal and must survive persistence so a reloaded turn clears the panel exactly like
    the live lane; ``items or None`` would have collapsed it back to absence."""

    return todo_state_items(value) if isinstance(value, list) else None


def _plan_count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def safe_plan_progress(value: Any) -> dict[str, Any] | None:
    """The plan count ``tool_payloads.todo_plan_progress`` makes, re-bounded for persistence:
    ``{done, total, current, current_index}`` with ``0 <= done <= total``, ``current`` capped like a step's
    text and ``current_index`` within the plan; ``None`` for any other shape (nothing saved)."""

    if not isinstance(value, dict):
        return None
    done, total = _plan_count(value.get("done")), _plan_count(value.get("total"))
    if done is None or not total or done > total:
        return None
    current = safe_assignment_text(value.get("current"), limit=_TODO_STATE_MAX_CONTENT) or None
    index = _plan_count(value.get("current_index"))
    if current is None or not index or index > total:
        current, index = None, None
    return {"done": done, "total": total, "current": current, "current_index": index}


def safe_exit_code(value: Any) -> int | None:
    """:func:`strict_int` within ``-256..256``: exit codes can be negative (signal terminations), and ``True`` is
    not exit code 1."""

    # MUTATION: read a bool with int() here and
    # test_a_saved_tool_exit_code_keeps_signed_codes_and_drops_bools_and_out_of_range reddens.
    parsed = strict_int(value)
    return parsed if parsed is not None and -256 <= parsed <= 256 else None


def safe_file_label(value: Any) -> str | None:
    text = safe_assignment_text(value, limit=240)
    if not text:
        return None
    return None if has_secret_value(text) else mask_local_paths(text)
