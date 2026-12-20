"""The spawn half of the mission-chat background-work attribution seam.

A ``terminal(background=True, notify_on_complete=True)`` completion is delivered by the gateway's own
notification poller, keyed by the session the completion event names; that key must resolve to a persona chat
root, so the spawn side has to WRITE it (positive proof at spawn, never guessing at delivery: #64484).

``chat_root_session_key_scope``: the persona run binds its root chat session id into ``approval.gate``'s
session-key ContextVar (upstream's own public setter, no upstream file edited), so the terminal tool's existing
``get_current_session_key(default="") or task_id`` resolution stamps a resolvable root at spawn time.
"""

from __future__ import annotations

import json
from types import SimpleNamespace


from agent_runtime.chats import chat_root_session_key_scope

SENDER_ROOT = "persona_chat_personainst_neko_aaaaaaaaaaaa"


# ── the scope itself ────────────────────────────────────────────────────────


def test_scope_binds_only_persona_chat_roots():
    """Only ids that name a persona chat root enter upstream's key surface.

    A gateway key, a bare task id, or an empty id must leave the resolution
    exactly as it was — this scope exists to make attribution resolvable, not
    to widen what upstream's session key means.
    """

    from approval.gate import get_current_session_key

    assert get_current_session_key(default="") == ""
    with chat_root_session_key_scope("session:telegram-123"):
        assert get_current_session_key(default="") == ""
    with chat_root_session_key_scope(None):
        assert get_current_session_key(default="") == ""
    with chat_root_session_key_scope(SENDER_ROOT):
        assert get_current_session_key(default="") == SENDER_ROOT
    assert get_current_session_key(default="") == ""


# ── spawn half: the terminal tool stamps the bound root ─────────────────────


def _minimal_terminal_config(cwd="/default"):
    return {
        "env_type": "local",
        "cwd": cwd,
        "timeout": 60,
        "lifetime_seconds": 3600,
    }


def _background_spawn_session_key(monkeypatch, task_id: str) -> str:
    """Run a REAL ``terminal_tool(background=True)`` dispatch against a fake
    registry and return the ``session_key`` it was spawned with."""

    import terminal_backends.process_registry as process_registry_mod
    from tools import terminal_tool

    class FakeEnv:
        env = {}
        cwd = "/workspace"

    class FakeRegistry:
        def __init__(self):
            self.calls = []
            self.pending_watchers = []

        def spawn_local(self, **kwargs):
            self.calls.append(kwargs)
            # The notify wiring after the spawn reads/writes these fields on
            # the returned session; a bare namespace would AttributeError and
            # convert the spawn into an error result.
            return SimpleNamespace(
                id="proc_attribution_probe",
                pid=4321,
                watcher_platform="",
                notify_on_complete=False,
            )

        def arm_completion_notice(self, session):
            # Upstream v1.0.7 arms the completion notice through the registry after the spawn.
            session.notify_on_complete = True

    registry = FakeRegistry()
    monkeypatch.setattr(terminal_tool, "_active_environments", {task_id: FakeEnv()})
    monkeypatch.setattr(terminal_tool, "_last_activity", {})
    monkeypatch.setattr(terminal_tool, "_session_cwd", {})
    monkeypatch.setattr(terminal_tool, "_task_env_overrides", {})
    monkeypatch.setattr(
        terminal_tool, "_get_env_config", lambda: _minimal_terminal_config()
    )
    monkeypatch.setattr(terminal_tool, "_start_cleanup_thread", lambda: None)
    monkeypatch.setattr(
        terminal_tool, "_resolve_container_task_id", lambda value: value or "default"
    )
    monkeypatch.setattr(
        terminal_tool,
        "_check_all_guards",
        lambda command, env_type, **kwargs: {"approved": True},
    )
    monkeypatch.setattr(process_registry_mod, "process_registry", registry)

    result = json.loads(
        terminal_tool.terminal_tool(
            command="sleep 1",
            task_id=task_id,
            background=True,
            notify_on_complete=True,
        )
    )
    assert result["exit_code"] == 0
    assert len(registry.calls) == 1
    return registry.calls[0]["session_key"]


def test_terminal_background_spawn_carries_the_bound_chat_root(monkeypatch):
    """Inside a persona run the spawn is keyed by the chat root, so the
    completion event it will produce names a session the gateway can resolve."""

    with chat_root_session_key_scope(SENDER_ROOT):
        assert _background_spawn_session_key(monkeypatch, "task-under-chat") == SENDER_ROOT


def test_terminal_background_spawn_outside_a_persona_run_is_unchanged(monkeypatch):
    """No scope bound → the historical task-id fallback, byte for byte."""

    assert _background_spawn_session_key(monkeypatch, "task-plain") == "task-plain"
