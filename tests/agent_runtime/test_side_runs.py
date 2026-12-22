"""A run upstream starts beside a chat (``/bg``, a preview's restart) is refused in an agent's profile, where none of the
agent's rules would hold it, and stays upstream's in a plain one (``chat_turn.engine.side_runs``)."""

from __future__ import annotations

import asyncio
import dataclasses

import pytest

from agent_runtime.chat_turn import side_run_refusal
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture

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
    from agent_runtime.chat_turn.engine import side_runs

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


def test_a_side_run_whose_agent_does_not_read_is_refused(monkeypatch, tmp_path):
    from gateway import session_cron

    from agent_runtime import agents

    monkeypatch.setattr(agents, "profile_personas", lambda _home: [object()])
    assert side_run_refusal("bg_1a2b3c") is None  # the person's own terminal: this process runs no chats
    monkeypatch.setattr(session_cron, "owner_for_home", lambda _home: ("authority", "loop"))
    assert side_run_refusal("bg_1a2b3c") and side_run_refusal("preview_1a2b3c")
    assert side_run_refusal("local-1") is side_run_refusal(None) is None

    def unread(_home):
        raise OSError("unreadable")

    monkeypatch.setattr(agents, "profile_personas", unread)
    assert side_run_refusal("bg_120000_1a2b3c")


def test_a_side_runs_tool_call_is_refused_too(monkeypatch):
    """The first refusal's hook lets a run go on when it fails or runs out of time; this one's does not."""
    import importlib

    from gateway import session_cron

    from agent_runtime import agents
    from agent_runtime.chat_turn.engine import side_runs

    monkeypatch.setattr(agents, "profile_personas", lambda _home: [object()])
    monkeypatch.setattr(session_cron, "owner_for_home", lambda _home: ("authority", "loop"))
    plugin = importlib.import_module("plugins.eternia-harness")
    assert plugin.refuse_tool_call(tool_name="read_file", args={}, session_id="bg_1a2b3c") == {
        "action": "block", "message": side_runs.SIDE_RUN_REFUSED}
