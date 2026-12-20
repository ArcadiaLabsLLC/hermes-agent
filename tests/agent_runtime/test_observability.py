from __future__ import annotations

import json

from hermes_time import now

from agent_runtime.vocabulary import Event
from types import SimpleNamespace

Task = SimpleNamespace
from agent_runtime.observability import build_observability


class Store:
    def __init__(self, items):
        self.items = items

    def list_all(self):
        return list(self.items)


class EventLogStub:
    def __init__(self, events):
        self.events = events

    def tail(self, n):
        return list(self.events)[-n:]


def test_recent_events_include_redaction_safe_progress_summary():
    ts = now()
    event = Event(
        ts=ts,
        type="run.progress",
        task_id="task_log",
        run_id="run_log",
        persona_id="dev",
        payload={
            "summary": "Running targeted Mission Control widget tests",
            "status": "running",
            "tool_name": "flutter test",
            "state": "waiting_on_tool",
            "elapsed_seconds": 12,
            "path": "C:/Users/example/private.txt",
            "unsafe_extra": "private marker",
        },
    )

    obs = build_observability(
        events=[event],
        reference_time=ts,
    )

    assert obs["recent_events"] == [
        {
            "ts": ts,
            "type": "run.progress",
            "task_id": "task_log",
            "run_id": "run_log",
            "persona_id": "dev",
            "display_kind": "event",
            "display_title": "run.progress",
            "display_summary": "Running targeted Mission Control widget tests",
            "summary": "Running targeted Mission Control widget tests",
            "status": "running",
            "tool_name": "flutter test",
            "state": "waiting_on_tool",
            "elapsed_seconds": 12,
        }
    ]
    encoded = json.dumps(obs, default=str)
    assert "private marker" not in encoded
    assert "C:/Users" not in encoded


def test_legacy_proof_event_uses_generic_display_but_keeps_safe_quality_fields():
    # ``proof.attached`` was de-registered in S15 (no producer survives). This
    # pins the read side: a HISTORICAL log row carrying a de-registered type
    # still renders safely — the allowlist is checked on append only, never on
    # read, so old events never become unreadable.
    ts = now()
    event = Event(
        ts=ts,
        type="proof.attached",
        task_id="task_log",
        run_id="run_log",
        persona_id="dev",
        payload={
            "phase": "proof",
            "severity": "info",
            "step": "command_proof",
            "summary": "Command proof passed: exit 0, 467ms, proof proof_1",
            "status": "passed",
            "exit_code": 0,
            "duration_ms": 467,
            "proof_id": "proof_1",
            "next_expected": "request_qa_review",
            "detail": "C:/Users/example/private.log",
        },
    )

    obs = build_observability(
        events=[event],
        reference_time=ts,
    )

    assert obs["recent_events"] == [
        {
            "ts": ts,
            "type": "proof.attached",
            "task_id": "task_log",
            "run_id": "run_log",
            "persona_id": "dev",
            "display_kind": "event",
            "display_title": "proof.attached",
            "display_summary": "Command proof passed: exit 0, 467ms, proof proof_1",
            "artifact_refs": [{"kind": "proof", "id": "proof_1"}],
            "phase": "proof",
            "severity": "info",
            "step": "command_proof",
            "summary": "Command proof passed: exit 0, 467ms, proof proof_1",
            "status": "passed",
            "exit_code": 0,
            "duration_ms": 467,
            "proof_id": "proof_1",
            "next_expected": "request_qa_review",
            "detail": "…/private.log",
        }
    ]
    encoded = json.dumps(obs, default=str)
    assert "C:/Users" not in encoded


def test_recent_events_project_self_test_display_metadata():
    ts = now()
    event = Event(
        ts=ts,
        type="self_test.recorded",
        task_id="task_log",
        run_id="run_log",
        persona_id="dev",
        payload={
            "evidence_id": "selftest_123",
            "status": "passed",
            "stage_id": "stage_1",
            "command_label": "pytest tests/agent_runtime/test_observability.py -q",
            "redaction_status": "safe",
        },
    )

    obs = build_observability(
        events=[event],
        reference_time=ts,
    )

    summary = obs["recent_events"][0]
    assert summary["display_kind"] == "self_test"
    assert summary["display_title"] == "Self-test passed"
    assert summary["display_summary"] == "passed"
    assert summary["artifact_refs"] == [{"kind": "evidence", "id": "selftest_123"}]
    assert summary["redaction_status"] == "safe"
    assert summary["evidence_id"] == "selftest_123"


def test_recent_events_project_historical_run_closed_display_metadata():
    ts = now()
    event = Event(
        ts=ts,
        type="run.closed",
        task_id="task_log",
        run_id="run_log",
        persona_id="custom_reviewer",
        payload={"state": "completed", "reason": "handoff complete"},
    )

    obs = build_observability(events=[event], reference_time=ts)

    summary = obs["recent_events"][0]
    assert summary["display_kind"] == "run_closed"
    assert summary["display_title"] == "Run closed as completed"
    assert summary["display_summary"] == "handoff complete"


def test_recent_events_shorten_home_paths_and_scrub_credential_values():
    """A summary keeps its words; a home path is shortened to its name and a
    credential VALUE is replaced (plan redaction-one-value-redactor S3/S4)."""
    ts = now()
    values_and_shown = {
        "/home/user/project/.env": "…/.env",
        "/c/Users/beast/AppData/Local/run.log": "…/run.log",
        "/x/Unreal Engine/Engine/private.log": "…/private.log",
        "api" + "_key=abc123": "api_key=[REDACTED]",
        "auth" + "orization header present": "authorization header present",
        # "bearer <word>" is the Bearer-credential SHAPE: the value goes, case-folded.
        "bear" + "er credential marker": "Bearer [REDACTED] marker",
        "cred" + "ential=abc123": "credential=[REDACTED]",
        "coo" + "kie=sessionid": "cookie: [REDACTED]",
    }
    unsafe_values = list(values_and_shown)

    obs = build_observability(
        events=[
            Event(
                ts=ts,
                type="run.progress",
                task_id="task_log",
                run_id="run_log",
                persona_id="dev",
                payload={"summary": value},
            )
            for value in unsafe_values
        ],
        reference_time=ts,
    )

    shown = sorted(event["summary"] for event in obs["recent_events"])
    assert shown == sorted(values_and_shown.values())
    encoded = json.dumps(obs, default=str)
    for leaked in ("/home/user", "Users/beast", "Unreal Engine", "abc123", "sessionid"):
        assert leaked not in encoded


def test_recent_events_shorten_paths_in_new_dev_work_fields():
    ts = now()
    obs = build_observability(
        events=[
            Event(
                ts=ts,
                type="run.progress",
                task_id="task_log",
                run_id="run_log",
                persona_id="dev",
                payload={
                    "phase": "proof",
                    "step": "command_proof",
                    "detail": "/home/user/private.log",
                    "next_expected": "~/private/plan.md",
                    "error_class": "bearer credential marker",
                    "proof_id": "proof_safe",
                },
            )
        ],
        reference_time=ts,
    )

    event = obs["recent_events"][0]
    assert event["phase"] == "proof"
    assert event["step"] == "command_proof"
    assert event["proof_id"] == "proof_safe"
    # Shortened, not dropped; a secret WORD is not a secret.
    assert event["detail"] == "…/private.log"
    assert event["next_expected"] == "…/plan.md"
    assert event["error_class"] == "Bearer [REDACTED] marker"  # the Bearer shape
    encoded = json.dumps(obs, default=str)
    assert "/home/user" not in encoded
    assert "~/private" not in encoded


# S28 retargeted the three daemon-mode cases that stood here
# (`test_non_offline_daemon_without_heartbeat_is_critical`,
# `test_manual_mode_does_not_page_stale_idle_daemon_status`,
# `test_daemon_mode_treats_offline_daemon_as_critical`). Their subject was the
# `daemon_status` parameter, which both callers passed as `None` — the Mission
# Daemon was retired before this wave, so every daemon signal, freshness row,
# and intervention was derived from a `{"state": "offline"}` default. The
# removal contract lives at
# tests/agent_runtime/test_s28_status_observe_shrink.py::test_build_observability_no_longer_accepts_the_literal_fed_parameters
# (`:94`) and ::test_the_envelope_drops_every_row_those_parameters_fed (`:116`).
# This comment named ::test_the_daemon_and_task_intervention_families_are_gone,
# which has never existed -- repointed MCF-78 2026-08-20.
# What survives from them is the health-status derivation itself, which is
# parameter-independent and is pinned here.


def test_health_is_healthy_with_no_interventions_and_names_its_execution_mode():
    obs = build_observability(execution_mode="manual")

    assert obs["execution_mode"] == "manual"
    assert obs["interventions"] == []
    assert obs["health"]["status"] == "healthy"
    assert obs["health"]["summary"] == "Mission runtime observability is healthy"
    # No run or incident has a writer: every run / incident field keeps its wire name and answers its constant.
    assert obs["signals"] == {
        "running_runs": 0, "active_runs": 0, "queued_runs": 0, "waiting_runs": 0, "open_incidents": 0,
        "stalled_running_runs": 0,
        "self_heal": {"skill_fanout": 0, "failed_proof_reused": 0, "failed_proof_ignored": 0},
    }
    assert obs["active_runs"] == [] and obs["recent_runs"] == []
    assert obs["freshness"] == {"stalled_run_threshold_seconds": 900}
