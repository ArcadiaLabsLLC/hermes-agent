"""The operator summary each event carries: a redaction-safe ``summary`` (and a ``run.progress`` event id) stamped
on append."""

from __future__ import annotations

import re

from agent_runtime.vocabulary import Event, has_secret_value, mask_local_paths, scrub_display_text

__layer__ = "stores"

__all__ = ["OPERATOR_SUMMARY_EVENT_TYPES", "event_with_operator_summary", "operator_event_summary"]

# Every row here must also be in ``ALLOWED_EVENT_TYPES`` — a summary rule for a
# de-registered type describes a shape ``EventLog.append`` refuses, so it can
# only ever be exercised by a test minting an event no reader will ever see.
# S21 dropped ``delivery.intent``, ``patch.proposed``, ``role_session.closed``,
# and ``run.approval_required`` for exactly that reason (S15 de-registered all
# four), together with their branches in ``operator_event_summary``.
# S25 dropped ``run.opened`` under the same rule once its contract went (its
# writer ``RunStore.open_run`` went at S17). Historical rows are unaffected —
# ``append`` type-checks on WRITE only, so the 1,882 ``run.opened`` rows in the
# live log still read back — and none of them lose a rendered summary in
# practice: ``operator_event_summary``'s only read-side consumer is
# ``snapshot._event_display_projection``, which is reached solely from three
# task-scoped projections that have had ZERO callers since the ``Task`` record
# went at S8. ``repo_bundle.delivered`` went in the same pass and for the same
# rule, one commit behind its emitter: S24 deleted
# ``RepoBundleStore.mark_delivered``, the only writer that ever produced it,
# while every other ``repo_bundle.*`` type still rode a live
# ``RepoBundleStore.update``.
#
# S52 (2026-08-01) finished that lane: the whole ``RepoBundleStore`` WRITE side
# was deleted for want of a production caller, so ``repo_bundle.updated`` and
# ``repo_bundle.assigned`` -- the last two ``repo_bundle.*`` types in this
# frozenset -- were de-registered with it and removed from here. The S21/S25
# invariant is why this edit is not optional: this frozenset may not name a
# de-registered type, and ``operator_event_summary`` early-returns ``None``
# outside it, so their shared formatter arm became unreachable the moment the
# registration went and was removed in the same commit.
OPERATOR_SUMMARY_EVENT_TYPES = frozenset(
    {
        "run.closed",
        "run.progress",
        "run.tool.started",
        "run.tool.finished",
    }
)


def event_with_operator_summary(evt: Event) -> Event:
    """Ensure operator-visible events always carry a redaction-safe summary."""

    payload = evt.payload if isinstance(evt.payload, dict) else {}
    summary = operator_event_summary(evt)
    changed = payload is not evt.payload
    if evt.type == "run.progress" and not _summary_field_text(payload.get("event_id")):
        event_id = _progress_event_id(evt, payload)
        if event_id:
            payload = dict(payload)
            payload["event_id"] = event_id
            changed = True
    if summary and _summary_field_text(payload.get("summary")) != summary:
        payload = dict(payload)
        payload["summary"] = summary
        changed = True
    if not changed:
        return evt
    return Event(
        ts=evt.ts,
        type=evt.type,
        task_id=evt.task_id,
        run_id=evt.run_id,
        persona_id=evt.persona_id,
        payload=payload,
        session_id=evt.session_id,
        turn_id=evt.turn_id,
    )


def operator_event_summary(evt: Event) -> str | None:
    if evt.type not in OPERATOR_SUMMARY_EVENT_TYPES:
        return None
    payload = evt.payload if isinstance(evt.payload, dict) else {}
    existing = _summary_field_text(payload.get("summary"))
    if existing:
        return existing
    event_type = evt.type
    if event_type == "run.closed":
        actor = _label(evt.persona_id, "agent")
        state = _summary_field_text(payload.get("state")) or "closed"
        decision = _summary_field_text(payload.get("decision_type"))
        return f"Closed {actor} run as {state}" + (f" after {decision}." if decision else ".")
    # S52 removed the shared ``repo_bundle.assigned`` / ``repo_bundle.updated``
    # arm that stood here. Both types left OPERATOR_SUMMARY_EVENT_TYPES with the
    # RepoBundleStore write lane, and this function early-returns None above for
    # anything outside that frozenset, so the arm was unreachable the moment the
    # registration went -- the same S25 rule that retired the ``delivered`` arm
    # and its ``_safe_int`` helper.
    if event_type == "run.progress":
        parts = [
            _summary_field_text(payload.get("phase")),
            _summary_field_text(payload.get("step")),
            _summary_field_text(payload.get("status")),
        ]
        text = " ".join(part for part in parts if part)
        return f"Progress: {text}." if text else "Run progress update."
    if event_type.startswith("run.tool."):
        tool = (
            _summary_field_text(payload.get("tool_name"))
            or _summary_field_text(payload.get("tool"))
            or "tool"
        )
        finished = "started" if event_type.endswith(".started") else "finished"
        status = _summary_field_text(payload.get("status")) or finished
        return f"{tool} {status}."
    return event_type.replace(".", " ").title() + "."


def _progress_event_id(evt: Event, payload: dict) -> str | None:
    run_id = _safe_token(evt.run_id) or _safe_token(payload.get("run_id"))
    if not run_id:
        return None
    phase = _safe_token(payload.get("phase"))
    if not phase:
        return None
    step = _safe_token(payload.get("step")) or "update"
    command_index = _safe_token(payload.get("command_index"))
    timing_key = _safe_token(payload.get("timing_key"))
    proof_id = _safe_token(payload.get("proof_id"))
    parts = ["progress", run_id, phase, step]
    for value in (command_index, timing_key, proof_id):
        if value:
            parts.append(value)
    return ":".join(parts)


def _summary_field_text(value, *, limit: int = 240) -> str | None:
    if value is None:
        return None
    text = scrub_display_text(" ".join(str(value).strip().split()))
    if not text:
        return None
    return f"{text[: limit - 3]}..." if len(text) > limit else text


def _label(value, fallback: str) -> str:
    return (_summary_field_text(value, limit=80) or fallback).replace("_", " ")


def _safe_token(value) -> str | None:
    text = str(value or "").strip()
    if not text or has_secret_value(text):
        return None
    safe = re.sub(r"[^A-Za-z0-9_.:-]+", "_", mask_local_paths(text))[:120].strip("_")
    return safe or None
