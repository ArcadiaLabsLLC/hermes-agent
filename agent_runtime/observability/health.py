from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from hermes_time import now

from agent_runtime.vocabulary import Event
from agent_runtime.vocabulary import clip_display_text, safe_file_labels, scrub_display_text

__layer__ = "stores"

DEFAULT_RUN_STALLED_AFTER_SECONDS = 900


def build_observability(
    *,
    events: list[Event] | None = None,
    reference_time: datetime | None = None,
    execution_mode: str = "manual",
) -> dict[str, Any]:
    """Build redaction-safe Mission Control observability envelope.

    This envelope is intended for Launcher and CLI health surfaces. It never
    exposes raw model outputs, file paths, proof artifact paths, or secrets.
    No run or incident has a writer, so every run / incident field keeps its
    wire name and answers its constant: counts 0, lists empty, health healthy.
    """

    ref = reference_time or now()
    return {
        "schema_version": 1,
        "execution_mode": execution_mode,
        "generated_at": ref,
        "health": {
            "status": "healthy",
            "summary": "Mission runtime observability is healthy",
        },
        "freshness": {
            "stalled_run_threshold_seconds": DEFAULT_RUN_STALLED_AFTER_SECONDS,
        },
        "signals": {
            "running_runs": 0,
            "active_runs": 0,
            "queued_runs": 0,
            "waiting_runs": 0,
            "open_incidents": 0,
            "stalled_running_runs": 0,
            "self_heal": {"skill_fanout": 0, "failed_proof_reused": 0, "failed_proof_ignored": 0},
        },
        "interventions": [],
        "active_runs": [],
        "recent_events": [_event_summary(event) for event in (events or [])],
        "recent_runs": [],
    }


def _event_summary(event: Event) -> dict[str, Any]:
    data: dict[str, Any] = {
        "ts": event.ts,
        "type": event.type,
        "task_id": event.task_id,
        "run_id": event.run_id,
        "persona_id": event.persona_id,
    }
    data.update(_event_display_projection(event))
    data.update(_safe_event_payload(event.payload))
    return data


def _event_display_projection(event: Event) -> dict[str, Any]:
    payload = event.payload if isinstance(event.payload, dict) else {}
    kind = _event_display_kind(event.type, payload)
    title = _event_display_title(event.type, payload, kind)
    summary = clip_display_text(payload.get("summary") or payload.get("status") or payload.get("reason") or "")
    refs: list[dict[str, str]] = []
    for key in ("proof_id", "evidence_id", "packet_id"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            refs.append({"kind": key.removesuffix("_id"), "id": value.strip()[:160]})
    result: dict[str, Any] = {
        "display_kind": kind,
        "display_title": title,
    }
    if summary:
        result["display_summary"] = summary
    if refs:
        result["artifact_refs"] = refs
    if isinstance(payload.get("redaction_status"), str):
        result["redaction_status"] = payload["redaction_status"]
    return result


#: Event types whose display kind is the type itself. S21: the ``qa.verdict_recorded`` arm and
#: ``task.blocked`` were dropped — S15 de-registered both, so ``EventLog.append`` refuses them and
#: no event reaching this classifier can carry either type. ``incident.opened`` is the surviving
#: producer of the ``blocker`` kind.
_EXACT_EVENT_KINDS: dict[str, str] = {
    "self_test.recorded": "self_test",
    "run.closed": "run_closed",
    "incident.opened": "blocker",
}
_THINKING_STEPS = frozenset({"reasoning_summary", "decision_summary"})
#: The kinds no exact type names, in precedence order: (predicate over (event_type, payload), kind).
_RULED_EVENT_KINDS: tuple[tuple[Callable[[str, dict[str, Any]], bool], str], ...] = (
    (lambda event_type, payload: event_type == "packet.recorded" and str(payload.get("packet_type") or "") == "delivery",
     "delivery"),
    (lambda event_type, payload: event_type == "packet.recorded", "handoff"),
    (lambda event_type, payload: event_type.startswith("run.tool."), "tool_call"),
    (lambda event_type, payload: event_type == "run.progress" and str(payload.get("step") or "") in _THINKING_STEPS,
     "thinking_summary"),
)


def _event_display_kind(event_type: str, payload: dict[str, Any]) -> str:
    exact = _EXACT_EVENT_KINDS.get(event_type)
    if exact is not None:
        return exact
    for matches, kind in _RULED_EVENT_KINDS:
        if matches(event_type, payload):
            return kind
    return "event"


#: kind -> its title from (payload, event_type); a kind absent here is titled by its event type.
#: ``kind`` only ever comes from ``_event_display_kind``. S21 dropped the ``proof`` title (that
#: classifier never returned ``"proof"``) and the ``qa_verdict`` title (its producer went with
#: ``qa.verdict_recorded``).
_EVENT_TITLES: dict[str, Callable[[dict[str, Any], str], str]] = {
    "self_test": lambda payload, event_type: f"Self-test {payload.get('status') or 'recorded'}",
    "run_closed": lambda payload, event_type: (
        f"Run closed as {payload.get('state') or payload.get('status') or 'recorded'}"),
    "delivery": lambda payload, event_type: "Delivery packet",
    "blocker": lambda payload, event_type: "Blocker",
    "tool_call": lambda payload, event_type: f"Tool {payload.get('tool_name') or payload.get('tool') or event_type}",
}


def _event_display_title(event_type: str, payload: dict[str, Any], kind: str) -> str:
    title = _EVENT_TITLES.get(kind)
    return title(payload, event_type) if title is not None else event_type


def _safe_event_payload(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "summary", "status", "tool", "tool_name", "state", "elapsed_seconds", "api_calls",
        "phase", "severity", "step", "detail", "duration_ms", "iteration", "max_iterations",
        "compact_count", "exit_code", "total_tokens", "proof_id", "evidence_id", "packet_id", "proof_count",
        "incident_count", "decision_type", "validation_status", "error_class", "next_expected", "stage_id",
        "patch_summary", "code_summary", "file_summary", "changed_files", "files_touched",
        # Patch shape only: how many lines moved and which patch grammar. The
        # artifact PATH is deliberately absent, so a Telegram-grade reader
        # learns the size of a change and never where it lives (a path in prose
        # is shortened to its name by ``scrub_display_text`` below).
        "patch_adds", "patch_dels", "patch_mode",
        "reasoning_summary", "envelope_id", "decision_count", "continuation_count",
        "model_invocation_count", "close_reason", "next_action_before", "next_action_after",
        "proof_ids_added_count", "incident_ids_opened_count", "session_id_present",
        "worker_session_id", "possession_state", "lease_owner",
        "api_calls_total", "input_tokens_total", "output_tokens_total", "total_tokens_total",
        "tool_turns_total", "would_continue", "watchdog_warnings",
        "autonomy_packet_id", "context_receipt_id", "selected_skill_count",
        "rejected_skill_count", "read_search_limit", "proof_retry_limit",
        "proof_command_limit", "skill_load_limit", "context_event_count",
        "context_proof_count", "context_incident_count", "context_size_estimate",
        "proof_intent", "environment_fingerprint", "environment_fingerprint_status",
        "display_kind", "display_title", "display_summary", "redaction_status", "gate_source",
        "patch_count", "test_count", "read_search_count",
        "new_evidence_count", "packet_repair_count", "invalid_packet_count",
        "malformed_packet_count", "recovery_action", "recovery_reason",
        "scope_recovery", "handoff_target", "waiting_on_persona_id",
    }
    safe: dict[str, Any] = {}
    for key in allowed:
        value = payload.get(key)
        shaped = _SHAPED_PAYLOAD_FIELDS.get(key)
        if shaped is not None and isinstance(value, shaped[0]):
            projected = shaped[1](value)
            if projected:
                safe[key] = projected
            continue
        if isinstance(value, (str, int, float, bool)):
            safe[key] = scrub_display_text(value) if isinstance(value, str) else value
    return safe


#: Allowed payload fields with their own projection, keyed by field: (the shape
#: the value must have, the projection). A field whose value has another shape
#: falls back to the scalar rule every other allowed field takes.
_SHAPED_PAYLOAD_FIELDS: dict[str, tuple[type, Callable[[Any], Any]]] = {
    "changed_files": (list, lambda value: safe_file_labels(value)[:12]),
    "reasoning_summary": (str, lambda value: clip_display_text(value, ellipsis="…")),
}
