"""What a tool call shows beyond upstream's own events: the words of a call that runs, a finished call's extra fields,
the plan's state and count, and the safe label."""

from __future__ import annotations

import importlib
import json
from typing import Any, Callable
import re

from agent_runtime.upstream_doors import terminal_foreground_timeouts
from agent_runtime.vocabulary import (
    has_secret_value,
    operator_relative_paths,
)
from agent_runtime.chat_turn.record.plan_fields import todo_state_items
from agent_runtime.chat_turn.engine.profile_runner.dispatch_payloads import _agent_chat_target, _agent_chat_target_label
from agent_runtime.chat_turn.engine.profile_runner.operator_redaction import _patch_paths_from_invocation, _safe_operator_command, _safe_operator_target

__layer__ = "stores"

__all__ = [
    "_PATCH_MODES",
    "_candidate_file_values",
    "_patch_mode_token",
    "safe_label",
    "_terminal_timeout_seconds",
    "todo_plan_progress",
    "PATCH_TOOLS",
    "started_call",
    "tool_extra",
]


PATCH_TOOLS = frozenset({"patch", "apply_patch"})


def started_call(tool_name: str | None, args: Any) -> dict[str, Any]:
    """What the live view says of a call that runs: its words, a terminal call's command, and its deadline."""

    command = _safe_operator_command(args) or ""
    label = _agent_chat_target_label(tool_name, args) or _safe_operator_target(args)
    preview = command or ("Started tool" + (f" {tool_name}" if tool_name else "") + (f": {label}" if tool_name and label else ""))
    return {"preview": preview, "command": command, "timeout_seconds": _terminal_timeout_seconds(tool_name, args)}


def tool_extra(tool_name: str | None, args: Any, result: Any) -> dict[str, Any]:
    """What the operator console shows of a finished call beyond upstream's ``tool.complete``: the foreground
    terminal deadline, the dispatch target, the patch grammar, the changed paths and the plan's count. Empty for
    a call with none of them. Reads only: no diff artifact is written here."""

    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            pass
    extra: dict[str, Any] = {}
    timeout_seconds = _terminal_timeout_seconds(tool_name, args)
    if timeout_seconds is not None:
        extra["timeout_seconds"] = timeout_seconds
    target = _agent_chat_target(tool_name, args)
    if target:
        extra["dispatch_target"] = target
    normalized_tool = (tool_name or "").lower()
    if normalized_tool in PATCH_TOOLS:
        extra["patch_mode"] = _patch_mode_token(normalized_tool, args)
        paths = operator_relative_paths(_candidate_file_values(result, None) or _patch_paths_from_invocation(args))
    elif normalized_tool in {"write_file", "edit_file", "file.write", "file.edit"}:
        paths = operator_relative_paths(_candidate_file_values(result, args))
    else:
        paths = None
    if paths:
        extra["changed_paths"] = paths
    plan_progress = todo_plan_progress(_todo_list(tool_name, result, args))
    if plan_progress is not None:
        extra["plan_progress"] = plan_progress
    return extra


def _terminal_timeout_seconds(tool_name: str | None, invocation: Any) -> int | None:
    """The deadline a FOREGROUND ``terminal`` call will run under, else None.

    Read off the terminal tool's own config and cap — the authority
    ``_plan_execution`` reads. Imported, never sniffed off ``sys.modules``: a
    ``terminal`` call means the tool module is loaded in any real turn, and an
    answer that depended on what some earlier import happened to drag in would
    make this payload's shape a function of hidden import order. ``None`` for a
    background call, and for an over-cap request, which the tool promotes to a
    background process (``promoted_from_foreground_timeout``) rather than
    running in the foreground.
    """

    if (tool_name or "") != "terminal" or not isinstance(invocation, dict) or invocation.get("background"):
        return None
    requested = invocation.get("timeout")
    try:
        default, cap = terminal_foreground_timeouts(importlib.import_module("tools.terminal_tool"))
    except Exception:
        return None
    if isinstance(requested, (int, float)) and not isinstance(requested, bool) and requested > 0:
        return None if requested > cap else int(requested)
    return default


#: The two patch grammars, and the only two tokens ``patch_mode`` may carry.
#: A value from an invocation is admitted only if it is one of these — an
#: unrecognized mode falls back to the tool's own default rather than putting
#: caller-supplied prose on the wire.
_PATCH_MODES = ("replace", "patch")


def _patch_mode_token(normalized_tool: str, invocation: Any) -> str:
    """Which patch grammar this call used: ``replace`` (old/new string) or
    ``patch`` (V4A).

    The invocation is the authority when it names a valid mode. Absent that, the
    default is the tool's: ``patch`` defaults to replace mode exactly like
    ``patch_tool(mode="replace")`` does, and ``apply_patch`` is V4A-only.
    """

    if isinstance(invocation, dict):
        mode = str(invocation.get("mode") or "").strip().lower()
        if mode in _PATCH_MODES:
            return mode
    return "patch" if normalized_tool == "apply_patch" else "replace"


def _candidate_file_values(result: Any, invocation: Any) -> list[Any]:
    values: list[Any] = []
    for source in (result, invocation):
        if not isinstance(source, dict):
            continue
        for key in ("files_modified", "modified_files", "changed_files", "files", "path", "file_path", "target_path"):
            value = source.get(key)
            if isinstance(value, list):
                values.extend(value)
            elif value:
                values.append(value)
    return values


def _todo_list(tool_name: str | None, result: Any, args: Any) -> list[Any] | None:
    """The plan a ``todo`` call left: the list its result names (what the store holds), else the one it was asked to
    write. None for another tool, and for a refused write: the store then keeps its earlier list, so what was asked
    is not the plan (RT-TODO-REJECTED-WRITE-PROJECTION)."""

    if (tool_name or "").lower() not in {"todo", "todo_list"} or _todo_write_rejected(result):
        return None
    todos = _todo_items_from(result)
    return _todo_items_from(args) if todos is None else todos


#: Statuses a plan summary counts as resolved — cancelled is resolved, like Eternia's
#: ``AgentPlan.progress`` (``AGENT_PLAN_EVERYWHERE_2026-11-14.md`` §6), so the compact
#: line and the full plan can never count differently.
_TODO_RESOLVED_STATUS = frozenset({"completed", "cancelled"})


def _todo_outline(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``items`` in the outline's reading order: every step follows its parent, children in the agent's order,
    top-level steps in the agent's order; a step only a cycle reaches is read as top-level where it is first met.

    The order Eternia's ``AgentPlan.outline`` (``lib/features/agent_console/plan/agent_plan.dart``) lists the plan
    in, so the place :func:`todo_plan_progress` names is the place the plan strip counts."""

    children: dict[str, list[int]] = {}
    for index, item in enumerate(items):
        if item.get("parent"):
            children.setdefault(item["parent"], []).append(index)
    placed: set[int] = set()
    ordered: list[dict[str, Any]] = []

    def place(index: int) -> None:
        stack = [index]
        while stack:
            at = stack.pop()
            if at in placed:
                continue
            placed.add(at)
            ordered.append(items[at])
            stack.extend(reversed(children.get(items[at]["id"], [])))

    for index, item in enumerate(items):
        if not item.get("parent"):
            place(index)
    for index in range(len(items)):
        place(index)
    return ordered


def todo_plan_progress(todos: Any) -> dict[str, Any] | None:
    """``{done, total, current, current_index}`` of a raw todo list, or None when there is no plan.

    RT-RUNNING-CHAT-TURN-CARRIES-PLAN-PROGRESS: the running-work row's plan summary.
    Counted over the SAME bounded list :func:`todo_state_items` emits; ``current`` is
    the first in-progress step's text in the outline's reading order (capped like ``todo_state``),
    ``current_index`` its 1-based place there (RT-PLAN-PROGRESS-NAMES-THE-CURRENT-STEPS-POSITION: the count
    Eternia's plan strip shows, so the card no longer guesses done+1 for a plan worked out of order); both None
    when no step is in progress. A summary, never the list: the running-work frame is frequent."""

    if not isinstance(todos, (list, tuple)):
        return None
    items = todo_state_items(list(todos))
    if not items:
        return None
    outline = _todo_outline(items)
    at = next((index for index, item in enumerate(outline) if item["status"] == "in_progress"), None)
    return {
        "done": sum(1 for item in items if item["status"] in _TODO_RESOLVED_STATUS),
        "total": len(items),
        "current": None if at is None else outline[at]["content"],
        "current_index": None if at is None else at + 1,
    }


def _todo_write_rejected(result: Any) -> bool:
    """The todo tool refused the write: its result is a ``tool_error`` mapping
    (``{"error": ...}``) carrying no list. ``TodoStore.write`` leaves the prior
    list untouched on that path, so nothing about the plan changed."""

    value: Any = result
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError, ValueError):
            return False
    return isinstance(value, dict) and bool(value.get("error")) and not isinstance(value.get("todos"), list)


def _todo_items_from(source: Any) -> list[Any] | None:
    """Recover the ``todos`` list from a todo tool result/invocation.

    Accepts the JSON-string result (``{"todos": [...], "summary": {...}}``), a
    dict result/invocation carrying ``todos``, or a bare list. Returns ``None``
    when no list is recoverable."""

    value: Any = source
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError, ValueError):
            return None
    for kind, extract in _TODO_SOURCES:
        if isinstance(value, kind):
            return extract(value)
    return None


def _todos_of_mapping(value: dict) -> list[Any] | None:
    todos = value.get("todos")
    return todos if isinstance(todos, list) else None


#: Where a decoded todo source keeps its list, by shape (the string guard above
#: decodes first): a result/invocation mapping carries ``todos``; a bare list IS it.
_TODO_SOURCES: tuple[tuple[type, Callable[[Any], list[Any] | None]], ...] = (
    (dict, _todos_of_mapping),
    (list, lambda value: value),
)


def safe_label(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text or has_secret_value(text):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", text):
        return None
    return text
