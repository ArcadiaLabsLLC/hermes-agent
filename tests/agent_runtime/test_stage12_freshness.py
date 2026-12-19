"""Stage 12 read-path freshness hardening tests.

Mission Control's read path is watermark-gated on the EventLog offset, so any
store mutation that changes client-visible snapshot state without appending an
event is invisible to every stream consumer (docs/agent-runtime-harness/
archive/2026-08-22-pre-consolidation/12-read-path-freshness-hardening.md). These tests pin the Stage 12 fixes:
event-coupled mutations at the store chokepoint, the blueprint-save event, the
stream fingerprint backstop, and contract-validated appends.
"""

import importlib.util
from types import SimpleNamespace

from agent_runtime.store import events_path
from agent_runtime.store import EventLog


def test_blueprint_save_command_is_removed_with_stage_graph():
    from hermes_cli.harness_parts import parser as harness_tree

    assert not hasattr(harness_tree, "_cmd_blueprint_save")


def test_blueprint_catalog_store_is_removed_with_stage_graph():
    assert importlib.util.find_spec("agent_runtime.blueprints") is None


# ── Slice B1: emission lives at the STORE chokepoint, not the CLI verb ──────


def _offset() -> int:
    path = events_path()
    return path.stat().st_size if path.exists() else 0


def test_workspace_set_active_emits_at_store_level_and_advances_offset():
    from agent_runtime.store import WorkspaceStore

    workspace = WorkspaceStore().create(name="Chokepoint WS")
    before = _offset()
    WorkspaceStore().set_active(workspace.id)  # programmatic caller, NO CLI verb
    assert _offset() > before

    event = EventLog().tail(1)[0]
    assert event.type == "workspace.activated"
    assert event.payload["workspace_id"] == workspace.id
    assert event.payload["name"] == "Chokepoint WS"


def test_realm_set_active_clear_emits_cleared_payload():
    from agent_runtime.store import RealmStore

    RealmStore().set_active(None)
    event = EventLog().tail(1)[0]
    assert event.type == "realm.activated"
    assert event.payload["cleared"] is True
    assert "realm_id" not in event.payload


def test_workspace_rename_emits_specific_event_exactly_once():
    from agent_runtime.store import WorkspaceStore

    workspace = WorkspaceStore().create(name="Before")
    WorkspaceStore().rename(workspace.id, "After")
    renames = [e for e in EventLog().tail(10) if e.type == "workspace.updated"]
    assert len(renames) == 1  # named mutator emits once; save(emit_event=False) inside
    assert renames[0].payload["change"] == "renamed"
    assert renames[0].payload["name"] == "After"


def test_agent_store_save_emits_persona_updated():
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    AgentStore().save(
        AgentPersona(
            id="stage12_persona",
            display_name="Stage 12",
            role="dev",
            model="m",
            provider="p",
            api_mode="codex_responses",
            system_prompt_path="dev.md",
        )
    )
    event = EventLog().tail(1)[0]
    assert event.type == "persona.updated"
    assert event.payload["persona_id"] == "stage12_persona"


# ── Slice C: stream backstop — bounded staleness for ANY write ──────────────


# ── Slice D: contract-validated appends — strict in CI, observe live ────────


def test_strict_mode_rejects_missing_summary_fields(monkeypatch):
    from hermes_time import now as _now

    from agent_runtime.vocabulary import Event

    monkeypatch.setenv("HERMES_EVENT_CONTRACT_STRICT", "1")
    import pytest

    with pytest.raises(ValueError, match="missing contract summary fields"):
        EventLog().append(Event(_now(), "realm.created", None, None, None, {}))
    assert EventLog().tail(1) == []


def test_observe_mode_warns_but_appends(monkeypatch, caplog):
    import logging

    from hermes_time import now as _now

    from agent_runtime.vocabulary import Event

    monkeypatch.delenv("HERMES_EVENT_CONTRACT_STRICT", raising=False)
    from agent_runtime.store import events as events_module

    events_module._WARNED_CONTRACT_SHAPES.clear()  # per-process warn dedupe
    with caplog.at_level(logging.WARNING, logger="agent_runtime.store.events"):
        EventLog().append(Event(_now(), "realm.created", None, None, None, {}))
    assert EventLog().tail(1)[0].type == "realm.created"
    assert any("missing contract summary fields" in record.message for record in caplog.records)


def test_strict_mode_accepts_contract_complete_payload(monkeypatch):
    from hermes_time import now as _now

    from agent_runtime.vocabulary import Event

    monkeypatch.setenv("HERMES_EVENT_CONTRACT_STRICT", "1")
    EventLog().append(
        Event(_now(), "realm.created", None, None, None, {"realm_id": "realm_x", "name": "X"})
    )
    assert EventLog().tail(1)[0].payload["realm_id"] == "realm_x"


# ── Slice F: heartbeat frames carry NO core (the launcher drops same-offset
# snapshots, so a heartbeat core would be a silently-dead channel) ──────────


def test_workspace_use_verb_emits_exactly_one_activation(capsys):
    """No double emission: the verb no longer appends on top of the store."""
    from hermes_cli.harness_parts.workspace_commands import _cmd_workspace_use
    from agent_runtime.store import WorkspaceStore

    workspace = WorkspaceStore().create(name="Verb WS")
    assert _cmd_workspace_use(SimpleNamespace(workspace_id=workspace.id, json=True)) == 0
    capsys.readouterr()
    activations = [
        e
        for e in EventLog().tail(10)
        if e.type == "workspace.activated" and e.payload.get("workspace_id") == workspace.id
    ]
    assert len(activations) == 1
