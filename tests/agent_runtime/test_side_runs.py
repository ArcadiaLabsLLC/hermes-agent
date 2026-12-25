"""A run upstream starts beside a chat (``/bg``, a preview's restart) is refused in an agent's profile, where none of the
agent's rules would hold it, and stays upstream's in a plain one (``chat_turn.engine.side_runs``)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from types import SimpleNamespace

import pytest

from agent_runtime.turn_run import side_run_refusal
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(180)  # a real gateway start and its turns


def _beside(authority, session_id, verb, **params):
    """What the chat's viewer is told when the run asked for with *verb* is over."""

    async def go():
        rpc, transport = await authority.client()
        await rpc("session.resume", session_id=session_id)
        await rpc(verb, session_id=session_id, **params)
        for _ in range(1200):
            await asyncio.sleep(0.05)
            for frame in transport.events:
                event = frame.get("params") or {}
                if event.get("type") in ("background.complete", "preview.restart.complete"):
                    return event["payload"]["text"]
        raise AssertionError("the run did not end")

    return authority.run(go())


def test_a_run_beside_an_agents_chat_is_refused_in_words_and_a_plain_profiles_runs(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.agents import AgentStore
    from agent_runtime.turn_run import side_runs

    authority, model, persona = persona_turns
    chat = authority.turn("hello").session_id
    asked = len(model.requests)
    ran = authority.home / "ran.txt"
    shell = {"tool": "terminal", "args": {"command": f"touch {ran}"}}
    for verb, params in (("prompt.background", {"text": "look"}), ("preview.restart", {"url": "http://127.0.0.1:9/"})):
        model.script = [shell, {"text": "ok"}]
        assert _beside(authority, chat, verb, **params) == side_runs.SIDE_RUN_REFUSED
    assert len(model.requests) == asked and not ran.exists()

    # The chat itself goes on, with its shell.
    model.script = [shell, {"text": "ok"}]
    assert authority.turn("go", session_id=chat).outcome == "completed" and ran.exists()

    # A profile no agent owns is upstream's.
    ran.unlink()
    AgentStore().save(dataclasses.replace(persona, hermes_profile=None))
    model.script = [shell, {"text": "ok"}]
    assert _beside(authority, chat, "prompt.background", text="look") == "ok" and ran.exists()


def test_a_side_run_whose_agent_does_not_read_is_refused(monkeypatch):
    from gateway import session_cron

    def owned(session_id):
        return side_run_refusal(session_id, lambda _home: ["neko"])

    assert owned("bg_1a2b3c") is None  # the person's own terminal: this process runs no chats
    monkeypatch.setattr(session_cron, "owner_for_home", lambda _home: ("authority", "loop"))
    assert owned("bg_1a2b3c") and owned("preview_1a2b3c")
    assert owned("local-1") is owned(None) is side_run_refusal("bg_1a2b3c", lambda _home: []) is None

    def unread(_home):
        raise OSError("unreadable")

    assert side_run_refusal("bg_120000_1a2b3c", unread)


def test_a_side_runs_tool_call_is_refused_too(monkeypatch):
    """The first refusal's hook lets a run go on when it fails or runs out of time; this one's does not."""
    import importlib

    from gateway import session_cron

    from agent_runtime import agents
    from agent_runtime.turn_run import side_runs

    monkeypatch.setattr(agents, "profile_personas", lambda _home: [object()])
    monkeypatch.setattr(session_cron, "owner_for_home", lambda _home: ("authority", "loop"))
    plugin = importlib.import_module("plugins.eternia-harness")
    assert plugin.refuse_tool_call(tool_name="read_file", args={}, session_id="bg_1a2b3c") == {
        "action": "block", "message": side_runs.SIDE_RUN_REFUSED}


def test_a_run_outside_eternia_ends_with_its_account(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    """Security: Eternia names the one account whose folder a Hermes outside it may work in; its start asked that, and so
    does each of its turns and tool calls."""
    from agent_runtime.serve.lifecycle import account_left

    authority, model, _persona = persona_turns
    record, ran, ours = tmp_path / "namespace-active.json", tmp_path / "ran", "acct-0123456789abcdef"
    # What the check reads alone: the shared owner's folders are no account's.
    environ = {"HERMES_DEPENDENCY_ROOT": str(tmp_path), "HERMES_NAMESPACE": ours}
    monkeypatch.setattr(account_left, "os", SimpleNamespace(environ=environ))
    serves = "agent_runtime.serve.registry.serve_listing.another_serve_is_live"
    monkeypatch.setattr(serves, lambda _store: False)

    def names(account):
        record.write_text(json.dumps({"schema": 1, "namespace": account}), encoding="utf-8")

    # The account leaves while a turn runs: its next step is not made, and the next turn does not ask the model.
    names(ours)
    model.script = [{"tool": "terminal", "args": {"command": command}} for command in (f"mv '{record}' '{record}.gone'", f"touch '{ran}'")] + [{"text": "ok"}]
    authority.turn("go")
    assert not record.exists() and not ran.exists() and "no longer signed in to Eternia" in json.dumps(model.requests[-1])
    names("acct-fedcba9876543210")
    asked = len(model.requests)
    assert "no longer signed in to Eternia" in json.dumps(authority.turn("go").events) and len(model.requests) == asked
    refusal = account_left.account_left_refusal
    # The process with every chat, started from a terminal, goes on for an Eternia that is open; another one does not.
    monkeypatch.setattr(serves, lambda _store: True)
    for chats, said in (("theirs", None), (None, account_left.ACCOUNT_LEFT)):
        monkeypatch.setattr("gateway.session_cron.owner_for_home", lambda _home, chats=chats: chats)
        assert refusal() == said
    record.write_text("{", encoding="utf-8")
    assert refusal() == account_left.ACCOUNT_LEFT
    names(ours)
    assert refusal() is None
    record.unlink()
    environ["HERMES_LAUNCHER_SPAWNED"] = "1"  # Eternia's own
    assert refusal() is None
