"""The bounded copies of an agent's todo checklist and of its count: what they cannot read they drop, and they supply
nothing."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import safe_assignment_text, scrub_secret_values

__layer__ = "policy"

__all__ = [
    "TODO_STATUSES",
    "safe_plan_progress",
    "todo_state_items",
]


# The todo checklist's caps: a checklist row is a short line and the frame stays minimal (T7). The todo store's own caps are
# looser (MAX_TODO_CONTENT_CHARS 4000 / MAX_TODO_ITEMS 256); this is the compact operator-console copy.
_TODO_STATE_MAX_ITEMS = 64
_TODO_STATE_MAX_CONTENT = 240
_TODO_STATE_MAX_ID = 120
#: A todo item's statuses (upstream ``tools/todo_tool.py``'s).
TODO_STATUSES = frozenset({"pending", "in_progress", "completed", "cancelled"})


def todo_state_items(todos: list[Any]) -> list[dict[str, str]]:
    """The bounded ``{id, content, status, parent?}`` checklist of a raw todo list.

    A secret value in a step goes. Text is whitespace-collapsed; over-cap content is marked with an ellipsis, never cut silently; an unknown
    status reads ``pending``. RT-TODO-STATE-KEEPS-STEP-PARENT: ``parent`` (the todo tool's subtask link) is kept
    only when it names ANOTHER item inside the same capped list — a parent cut off by the item cap or naming
    nothing would nest a step under a row the client never receives."""

    items: list[dict[str, str]] = []
    parents: list[str] = []
    for raw in todos[:_TODO_STATE_MAX_ITEMS]:
        if not isinstance(raw, dict):
            continue
        item_id = safe_assignment_text(raw.get("id"), limit=_TODO_STATE_MAX_ID) or "?"
        # MUTATION: leave the scrub out and test_a_step_shows_no_secret_value reddens. Before the cut: a cut key has no shape.
        content = safe_assignment_text(scrub_secret_values(str(raw.get("content") or "")), limit=_TODO_STATE_MAX_CONTENT + 1) or "(no description)"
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

