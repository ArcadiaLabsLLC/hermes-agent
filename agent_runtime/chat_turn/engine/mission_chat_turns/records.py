"""The durable record shape: the read projection, the turn counts and the segment and tool elements.

``_safe_record`` (the read projection, with the journal metadata from ``journal_metadata``), ``operator_origin``
and the elements (segment / tool), whose bounded sub-shapes are ``plan_fields``'. One-directional sanitizers:
each drops what it cannot read and supplies nothing.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from agent_runtime.vocabulary import (
    HEX_DIGITS,
    non_negative_int,
    safe_assignment_text,
    safe_assignment_token,
)

from agent_runtime.chat_turn.engine.tool_call_outcome import carried_tool_outcome
from agent_runtime.chat_turn.engine.mission_chat_turns.states import TURN_STATE_PROJECTED, _record_state, turn_state
from agent_runtime.chat_turn.engine.mission_chat_turns.journal_metadata import safe_journal_metadata
from agent_runtime.chat_turn.engine.mission_chat_turns.plan_fields import safe_exit_code, safe_file_label, safe_plan_progress, safe_todo_state
from agent_runtime.vocabulary import (
    OPERATOR_COMMAND_MAX,
    OPERATOR_PATCH_ARTIFACT_MAX,
    OPERATOR_TOOL_INPUT_READ_MAX,
    OPERATOR_TOOL_RESULT_READ_MAX,
    operator_block_head,
    operator_line,
    operator_text,
)

__layer__ = "policy"

__all__ = ["ELEMENT_KINDS", "TURN_COUNTS_KEY", "TURN_ENDED_AT_KEY", "operator_origin", "turn_counts"]


_MAX_ELEMENTS = 80
_MAX_TEXT = 20000


# ---------------------------------------------------------------------------
# Record / element normalization (unchanged from the monolith design)
# ---------------------------------------------------------------------------


def operator_origin(installation, account, session_id, turn_id, request_id):
    """The stream token is lossy. Only the complete execution address identifies a send."""
    if (not all(isinstance(part, str) and part and part == part.strip()
                for part in (installation, account, session_id, turn_id, request_id))
            or len(account) != 64 or not set(account) <= HEX_DIGITS
            or request_id != safe_assignment_text(request_id, limit=200)
            or turn_id != safe_assignment_token(request_id)):
        return None
    return {"install_id": installation, "client_scope": account, "channel": "operator",
            "session_id": session_id, "turn_id": turn_id, "turn_request_id": request_id}


def _safe_record(
    record: dict[str, Any],
    *,
    client_message_id: str,
    origin_for=None,
    root_busy: Callable[[], bool] | None = None,
) -> dict[str, Any] | None:
    """The bounded read of one record. ``root_busy`` probes the chat's root lease; the reads pass it for the
    chat's newest record only (a chat runs one turn at a time), so an older one with no ended word reads
    ``interrupted``."""

    turn_id = safe_assignment_token(record.get("turn_id")) or safe_assignment_token(client_message_id)
    if not turn_id:
        return None
    started_at = safe_assignment_text(record.get("started_at"), limit=80)
    ended = _record_state(record)
    state = ended or turn_state(record, root_busy=root_busy is not None and root_busy())
    elements = _safe_elements(record.get("elements"))
    safe = {
        "client_message_id": client_message_id,
        "turn_id": turn_id,
        "state": state,
        "updated_at": safe_assignment_text(record.get("updated_at"), limit=80),
        # C8 turn-start anchor (write-ahead stamp). Absent on pre-C8 records —
        # consumers fall back to `updated_at`, never fabricate a start.
        **({"started_at": started_at} if started_at else {}),
        # The settle stamp the turn's settle wrote with its ended word; null while no ended word is stored.
        TURN_ENDED_AT_KEY: (safe_assignment_text(record.get(TURN_ENDED_AT_KEY), limit=80) or None) if ended else None,
        "elements": elements,
        TURN_COUNTS_KEY: _counted(elements),
    }
    safe.update(safe_journal_metadata(record))
    # The execution audience is private journal evidence. General projections never get it.
    if (origin_for and record.get("native_committed") is True and ended == TURN_STATE_PROJECTED
            and safe.get("native_assistant_message_id")
            and safe["native_assistant_message_id"] == record.get("native_assistant_message_id")):
        installation, account, root = origin_for
        if (record.get("execution_install") == installation and record.get("execution_account") == account
                and record.get("root_chat_session_id") == root):
            origin = operator_origin(installation, account, root, record.get("turn_id"), client_message_id)
            if origin:
                safe["origin"] = origin
    return safe


#: The two element kinds a turn record carries. A plain tuple, NOT a ``Final`` /
#: ``StrEnum`` vocabulary: ``segment`` / ``tool`` are spelled across
#: ``persona_chat_history``, ``stream``, ``progress`` and the launcher, and W0-G5
#: arm (c) would read every member of a declared vocabulary as a routed word
#: fork-wide (fork-hygiene row, lane R4 2026-09-25). ``_ELEMENT_FIELDS`` is its
#: one reader.
ELEMENT_KINDS = ("segment", "tool")


#: When the turn settled: stamped by the journal write that moves the record into a terminal state.
TURN_ENDED_AT_KEY = "ended_at"
#: ``{tools, commands, failures, timeouts}``, counted off the record's own elements, so a live turn's
#: ``turn.end`` and its reloaded record say the same numbers (:func:`turn_counts`).
TURN_COUNTS_KEY = "counts"


def turn_counts(elements: Any) -> dict[str, int]:
    """The turn's tool calls (``tools``), those that ran a command (``commands``), and how many ended
    ``failed`` (``failures``) and ``timed_out`` (``timeouts``), off its raw or stored elements."""

    return _counted(_safe_elements(elements))


def _counted(elements: list[dict[str, Any]]) -> dict[str, int]:
    tools = [element for element in elements if element["kind"] == "tool"]
    return {
        "tools": len(tools),
        "commands": sum(1 for tool in tools if tool.get("command")),
        "failures": sum(1 for tool in tools if tool.get("outcome") == "failed"),
        "timeouts": sum(1 for tool in tools if tool.get("outcome") == "timed_out"),
    }


def _safe_elements(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    elements = [element for element in map(_safe_element, value[:_MAX_ELEMENTS]) if element is not None]
    return sorted(elements, key=lambda item: (int(item.get("seq") or 0), str(item.get("id") or "")))


def _safe_element(raw: Any) -> dict[str, Any] | None:
    """One element: the fields every kind carries, then its own kind's fields."""

    if not isinstance(raw, dict):
        return None
    kind = safe_assignment_token(raw.get("kind"))
    element_id = safe_assignment_text(raw.get("id"), limit=240)
    turn_id = safe_assignment_token(raw.get("turn_id"))
    try:
        seq = int(raw.get("seq"))
    except Exception:
        return None
    if kind not in ELEMENT_KINDS or not element_id or not turn_id:
        return None
    return {
        "kind": kind,
        "id": element_id,
        "turn_id": turn_id,
        "seq": seq,
        "state": safe_assignment_token(raw.get("state")) or "settled",
        **_settled_at(raw),
        **_ELEMENT_FIELDS[kind](raw),
    }


def _settled_at(raw: dict[str, Any]) -> dict[str, str]:
    """When this element settled (RT-TURN-ELEMENT-TIMESTAMPS): the producer's
    ``now_iso_micro`` stamp at segment end / tool finish, so a reloaded turn's
    rows each carry their own time. Absent-when-absent — a pre-stamp record or
    an element that never settled gains no key."""

    stamp = safe_assignment_text(raw.get("settled_at"), limit=40)
    return {"settled_at": stamp} if stamp else {}


def _segment_fields(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "seg_type": safe_assignment_token(raw.get("seg_type")) or "answer",
        "text": safe_assignment_text(raw.get("text"), limit=_MAX_TEXT) or "",
        "ttft_ms": non_negative_int(raw.get("ttft_ms")),
        "duration_ms": non_negative_int(raw.get("duration_ms")),
        "redacted": bool(raw.get("redacted")),
    }


def _tool_fields(raw: dict[str, Any]) -> dict[str, Any]:
    files = raw.get("files")
    safe_files = [safe_file_label(item) for item in files[:20]] if isinstance(files, list) else []
    fields: dict[str, Any] = {
        "name": safe_assignment_token(raw.get("name")) or "tool",
        "tool_call_id": safe_assignment_text(raw.get("tool_call_id"), limit=240) or None,
        "args": safe_assignment_text(raw.get("args"), limit=800),
        "command": operator_line(raw.get("command"), limit=OPERATOR_COMMAND_MAX) or "",
        "status": safe_assignment_token(raw.get("status")) or None,
        "summary": safe_assignment_text(raw.get("summary"), limit=1200),
        "detail": safe_assignment_text(raw.get("detail"), limit=1200),
        # Each line through the operator-view rule before the record folds them to one.
        "output": safe_assignment_text(operator_text(raw.get("output")), limit=_MAX_TEXT),
        "exit_code": safe_exit_code(raw.get("exit_code")),
        "duration_ms": non_negative_int(raw.get("duration_ms")),
        "files": [item for item in safe_files if item],
        "redacted": bool(raw.get("redacted")),
        # Generic tool input/result record — block-preserving, through the one
        # operator-view rule the producer and the progress sink ran
        # (``vocabulary.operator_view``; idempotent) under its read-side caps.
        "tool_input": operator_block_head(raw.get("tool_input"), limit=OPERATOR_TOOL_INPUT_READ_MAX),
        "tool_result": operator_block_head(raw.get("tool_result"), limit=OPERATOR_TOOL_RESULT_READ_MAX),
    }
    # T7: preserve the todo tool's structured checklist (id/content/status)
    # so the operator console can render it after the turn persists. Bounded
    # again here (defence in depth over the producer cap).
    # T9d: keep an explicit EMPTY list too (`is not None`, not truthiness) —
    # a cleared checklist persists as `todo_state: []` so a reloaded turn
    # clears the panel exactly like the live lane. `safe_todo_state`
    # returns None only for a truly absent/non-list value, so non-todo
    # elements still gain no key.
    todo_state = safe_todo_state(raw.get("todo_state"))
    if todo_state is not None:
        fields["todo_state"] = todo_state
    # RT-FU-A-SAVED-AGENT-PLAN-CARRIES-HERMES-OWN-COUNT: the count the producer made
    # (``tool_payloads.todo_plan_progress``) is saved beside the list, so a reopened
    # chat's plan arrives with Hermes' own count and Eternia never sums the steps.
    plan_progress = safe_plan_progress(raw.get("plan_progress"))
    if plan_progress is not None:
        fields["plan_progress"] = plan_progress
    # Patch observability: the diff artifact's path and its +/− counts,
    # re-bounded here (defence in depth over the producer cap) so a
    # reloaded turn offers the same viewer affordance the live one did.
    # Keyed absent-when-absent — a non-patch element gains nothing.
    patch_artifact = operator_line(raw.get("patch_artifact"), limit=OPERATOR_PATCH_ARTIFACT_MAX)
    if patch_artifact:
        fields["patch_artifact"] = patch_artifact
    patch_mode = safe_assignment_token(raw.get("patch_mode"))
    if patch_mode:
        fields["patch_mode"] = patch_mode
    # RW3: how the call ENDED (`passed` / `failed` / `timed_out`) and the
    # foreground deadline it ran under, so a reloaded turn says "timed out at
    # 180 s" exactly as the live stream did. Absent-when-absent.
    fields.update(carried_tool_outcome(raw))
    timeout_seconds = non_negative_int(raw.get("timeout_seconds"))
    if timeout_seconds is not None:
        fields["timeout_seconds"] = timeout_seconds
    for count_key in ("patch_adds", "patch_dels"):
        count = non_negative_int(raw.get(count_key))
        if count is not None:
            fields[count_key] = count
    return fields


#: Routing is data (program rule 12): one builder per element kind.
_ELEMENT_FIELDS: Mapping[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "segment": _segment_fields,
    "tool": _tool_fields,
}
