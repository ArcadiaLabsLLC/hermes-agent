"""One trace event projected to a redaction-safe operator row.

Separate because it is pure shaping over one event; nothing here reads a store.
"""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.vocabulary import (
    OPERATOR_COMMAND_FULL_MAX,
    OPERATOR_DISPATCH_ORDER_READ_MAX,
    OPERATOR_DISPATCH_TARGET_MAX,
    OPERATOR_OUTPUT_READ_MAX,
    OPERATOR_PATCH_ARTIFACT_MAX,
    OPERATOR_TARGET_MAX,
    OPERATOR_TOOL_INPUT_READ_MAX,
    OPERATOR_TOOL_RESULT_READ_MAX,
    operator_block_head,
    operator_file_labels,
    operator_line,
    operator_output_tail,
    operator_relative_paths,
)
from agent_runtime.vocabulary import strict_int
from agent_runtime.chat_turn import carried_tool_outcome
from agent_runtime.observability import REASONING_USAGE_STEP
from agent_runtime.chats.sessions.transcript_order import TURN_SEQ_CONTENT
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    MAX_PERSONA_CHAT_MESSAGE_TAIL,
    _SECRET_RE,
    _TRACE_FETCH_CEILING,
    _TRACE_FETCH_HEADROOM,
)

__layer__ = "policy"
__all__ = [
    "_bounded_message_tail",
    "_trace_entry",
    "_trace_fetch_limit",
]


def _trace_entry(event: Any) -> dict[str, Any] | None:
    payload = getattr(event, "payload", None)
    if not isinstance(payload, dict):
        payload = {}
    event_type = safe_assignment_text(getattr(event, "type", None), limit=80)
    trace_event = {
        "run.tool.started": "tool_started",
        "run.tool.finished": "tool_finished",
        "run.progress": "progress",
        "task.transition": "progress",
        "persona_assignment.created": "assignment_created",
        "persona_assignment.closed": "assignment_closed",
    }.get(event_type)
    if trace_event is None:
        return None

    tool_name = _safe_trace_text(payload.get("tool_name") or payload.get("tool"), limit=120)
    summary = _trace_summary(event_type, payload)
    status = _safe_trace_text(payload.get("status") or payload.get("to") or payload.get("exit_code"), limit=80)
    files = operator_file_labels(payload.get("changed_files") or payload.get("files_touched"))
    turn_id = safe_assignment_text(
        getattr(event, "turn_id", None) or payload.get("turn_id"), limit=160
    )
    reasoning = (
        None
        if payload.get("reasoning_summary") == "_thinking"
        else operator_line(payload.get("reasoning_summary"), limit=500)
    )
    return {
        "kind": "harness_trace",
        "task_id": safe_assignment_text(getattr(event, "task_id", None), limit=160),
        "persona_id": safe_assignment_token(getattr(event, "persona_id", None)) or "unknown",
        "run_id": safe_assignment_text(getattr(event, "run_id", None), limit=160),
        "turn_id": turn_id,
        # C8 ordering key: turn-anchored trace content sits in the content band
        # (after the turn's operator row, before its terminal reply) so the
        # launcher's history+trace merge sorts on the key, never on the skew
        # between SessionDB stamps and this trace clock (F17).
        **({"turn_seq": TURN_SEQ_CONTENT} if turn_id else {}),
        "stage_id": _safe_trace_text(payload.get("stage_id"), limit=120),
        "event": trace_event,
        "tool_name": tool_name,
        "tool_call_id": safe_assignment_text(payload.get("tool_call_id"), limit=240) or None,
        "summary": summary,
        "files": files,
        "status": status,
        "ts": getattr(event, "ts", None),
        # Operator-console detail lane (Mission Control only): real command,
        # tool target, bounded output tail, and relative changed paths — each
        # through the one operator-view rule the producer and the progress sink
        # ran (``vocabulary.operator_view``; idempotent), under the read-side
        # caps. Key names mirror what the launcher's trace item parser reads.
        "command": operator_line(
            payload.get("command_full") or payload.get("command_label"), limit=OPERATOR_COMMAND_FULL_MAX
        ),
        # Per-step reasoning from the thinking callback. "_thinking" is the
        # legacy placeholder some historical events recorded — never content.
        "reasoning_summary": reasoning,
        # The stable id the progress sink minted for this summary and carried on
        # the live `reasoning.summary` frame (`reasoning_id` there) — the
        # launcher's live/stored pairing key. Only meaningful beside a summary
        # this projection kept, so it is dropped with one this filter refuses;
        # the others keep theirs (a gap, never a re-numbering).
        "reasoning_id": (
            _safe_reasoning_id(payload.get("reasoning_id")) if reasoning else None
        ),
        "target": operator_line(payload.get("target_label"), limit=OPERATOR_TARGET_MAX),
        # First-class agent-to-agent dispatch (G2): structured target persona +
        # the FULL order, carried straight from the agent_chat_send progress
        # payload. dispatch_order keeps its newline structure (block scrub), so
        # the console renders the whole briefing, not the 90-char target excerpt.
        "dispatch_target": operator_line(payload.get("dispatch_target"), limit=OPERATOR_DISPATCH_TARGET_MAX),
        "dispatch_order": operator_block_head(payload.get("dispatch_order"), limit=OPERATOR_DISPATCH_ORDER_READ_MAX),
        # Patch observability: the local diff artifact's PATH (operator-line
        # scrub — paths ALLOWED, secret-bearing lines still hidden; the
        # pathish-dropping `_safe_trace_text` would be wrong here and is right
        # for the mode token below), plus the +/− counts and the grammar used.
        # The diff BODY is not here and is not anywhere on this wire.
        "patch_artifact": operator_line(payload.get("patch_artifact"), limit=OPERATOR_PATCH_ARTIFACT_MAX),
        "patch_adds": strict_int(payload.get("patch_adds")),
        "patch_dels": strict_int(payload.get("patch_dels")),
        "patch_mode": _safe_trace_text(payload.get("patch_mode"), limit=20),
        "detail": operator_line(payload.get("detail"), limit=500),
        "output": operator_output_tail(payload.get("output"), limit=OPERATOR_OUTPUT_READ_MAX),
        # Generic tool input/result record (tools with no dedicated field):
        # key-per-line blocks, head-bounded like the producer's, under read caps
        # one marker margin above the progress sink's so its marker is never re-cut.
        "tool_input": operator_block_head(payload.get("tool_input"), limit=OPERATOR_TOOL_INPUT_READ_MAX),
        "tool_result": operator_block_head(payload.get("tool_result"), limit=OPERATOR_TOOL_RESULT_READ_MAX),
        "paths": operator_relative_paths(payload.get("changed_paths")),
        "duration_ms": strict_int(payload.get("duration_ms")),
        "exit_code": strict_int(payload.get("exit_code")),
        "skill_id": _safe_trace_text(payload.get("skill_name"), limit=120),
        "assignment_id": _safe_trace_text(payload.get("assignment_id"), limit=160),
        "persona_instance_id": _safe_trace_text(payload.get("persona_instance_id"), limit=160),
        "title": _safe_trace_text(payload.get("title"), limit=240),
        "message": _safe_trace_text(payload.get("message"), limit=1200),
        "repo": _safe_trace_text(payload.get("repo"), limit=160),
        "affected_paths": operator_file_labels(payload.get("affected_paths")),
        "proof_targets": _safe_trace_list_text(payload.get("proof_targets"), limit=240),
        "acceptance": _safe_trace_list_text(payload.get("acceptance"), limit=500),
        "non_goals": _safe_trace_list_text(payload.get("non_goals"), limit=500),
        "allowed_decisions": _safe_trace_list_text(payload.get("allowed_decisions"), limit=80),
        **_reasoning_usage_fields(payload),
        # How the call ended, as its finished event states it (`stopped` for a call a Stop killed,
        # beside `status: failed` for older readers) — carried, never read off the exit code.
        **(carried_tool_outcome(payload) if trace_event == "tool_finished" else {}),
    }


def _reasoning_usage_fields(payload: dict[str, Any]) -> dict[str, int]:
    """The turn-end ``reasoning_usage`` event's counts; ``{}`` on every other event.

    Present only on that one event, so no other entry grows a key; the
    accumulator folds them onto the turn's Thinking rows
    (``trace._fold_reasoning_usage``) and drops the carrier.
    """

    if payload.get("step") != REASONING_USAGE_STEP:
        return {}
    fields = {key: strict_int(payload.get(key)) for key in ("reasoning_tokens", "reasoning_ms")}
    return {key: value for key, value in fields.items() if value is not None and value >= 0}


def _first_safe_trace_text(*values: Any, limit: int) -> str | None:
    for value in values:
        safe = _safe_trace_text(value, limit=limit)
        if safe:
            return safe
    return None


def _trace_summary(event_type: str, payload: dict[str, Any]) -> str | None:
    if event_type.startswith("run.tool."):
        return _first_safe_trace_text(
            payload.get("command_label"),
            payload.get("file_summary"),
            payload.get("patch_summary"),
            payload.get("code_summary"),
            payload.get("summary"),
            limit=500,
        )
    if event_type == "run.progress":
        summary = _safe_trace_text(payload.get("summary"), limit=500)
        if summary in {"Run progress update.", "Run progress update"}:
            return None
        return summary
    return _first_safe_trace_text(
        payload.get("reason") if event_type == "task.transition" else None,
        payload.get("summary"),
        payload.get("patch_summary"),
        payload.get("code_summary"),
        payload.get("command_label"),
        payload.get("file_summary"),
        limit=500,
    )


def _safe_trace_text(value: Any, *, limit: int) -> str | None:
    text = safe_assignment_text(value, limit=limit)
    if not text:
        return None
    if _SECRET_RE.search(text) or _looks_pathish(text):
        return None
    return text


def _safe_trace_list_text(value: Any, *, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for item in value:
        text = safe_assignment_text(item, limit=limit)
        if not text or _SECRET_RE.search(text):
            continue
        items.append(text)
    return items[:12]


_REASONING_ID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,200}")


def _safe_reasoning_id(value: Any) -> str | None:
    """A minted ``<turn_id>_reasoning_<n>`` id, or None — never free text."""

    return value if isinstance(value, str) and _REASONING_ID_RE.fullmatch(value) else None


def _looks_pathish(value: str) -> bool:
    if ":/" in value or "\\" in value or value.startswith(("/", "~")):
        return True
    return bool(re.search(r"(^|\s)([A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+", value))


def _bounded_message_tail(value: int) -> int:
    try:
        parsed = int(value)
    except Exception:
        parsed = DEFAULT_PERSONA_CHAT_MESSAGE_TAIL
    return min(max(parsed, 1), MAX_PERSONA_CHAT_MESSAGE_TAIL)


def _trace_fetch_limit(tail: int, member_count: int) -> int:
    """Size the per-task event fetch so each agent can reach ``tail`` trace rows.

    The task's EventLog interleaves every agent's events plus non-trace rows
    (worker_session.*, heartbeats, …), so a flat window starves quiet agents.
    Scale by the agent count with headroom for that dilution, then hard-cap so
    the reverse file scan stays bounded.
    """

    agents = max(int(member_count or 0), 1)
    return min(max(tail * agents * _TRACE_FETCH_HEADROOM, tail), _TRACE_FETCH_CEILING)
