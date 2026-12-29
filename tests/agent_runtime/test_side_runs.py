"""A run upstream starts beside a chat (``/bg``, a preview's restart) is refused in an agent's profile, where none of the
agent's rules would hold it, and stays upstream's in a plain one (``chat_turn.engine.side_runs``)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.turn_run import side_run_refusal
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

ONE_AGENT = True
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
    shell = {"tool": "terminal", "args": {"command": f"touch {ran.as_posix()}"}}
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
    AgentStore().save(persona)  # the next test has the same agent


def _busy():
    raise PermissionError(13, "in use by another process")


def test_a_run_ends_with_its_account(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    """Security: Eternia says when an account left it, and names the one account whose folder a Hermes outside it may work
    in. Each turn and tool call asks both. Eternia closed, or an older one that says nothing, ends nothing it started."""
    import importlib

    from agent_runtime.serve.lifecycle import account_left

    authority, model, _persona = persona_turns
    ours, ran = "acct-0123456789abcdef", tmp_path / "ran"
    base, spaces = tmp_path / "hermes", tmp_path / "ns"
    outside, account = base / "namespace-active.json", spaces / ours / "account_profile.json"
    base.mkdir()
    account.parent.mkdir(parents=True)
    # What the check reads alone: the shared owner's folders are no account's.
    environ = {"HERMES_DEPENDENCY_ROOT": str(base), "HERMES_NAMESPACES_DIR": str(spaces), "HERMES_NAMESPACE": ours, "HERMES_LAUNCHER_SPAWNED": "1"}
    monkeypatch.setattr(account_left, "os", SimpleNamespace(environ=environ))
    here, gone = '{"display_name": "Tony"}', '{"signed_in": false}'
    us, them = (json.dumps({"schema": 1, "namespace": named}) for named in (ours, "acct-fedcba9876543210"))

    # The account leaves while a turn waits for its model: the step it answers with is not made.
    account.write_text(here, encoding="utf-8")
    leaves = SimpleNamespace(wait=lambda _seconds: account.write_text(gone, encoding="utf-8"))
    model.script = [{"tool": "terminal", "args": {"command": f"touch '{ran}'"}, "until": leaves}, {"text": "ok"}]
    authority.turn("go")
    assert not ran.exists() and "no longer signed in to Eternia" in json.dumps(model.requests[-1])

    # Nor is the model asked for the next turn.
    begins = importlib.import_module("plugins.eternia-harness").begin_turn(session_id="s")
    assert begins == {"action": "block", "message": account_left.ACCOUNT_LEFT}

    for mark, chats, opened, says, names, refused in [
            ("1", True, False, gone, None, True), ("1", True, False, "{", None, True), ("", False, True, gone, us, True),
            ("", True, True, gone, None, True), ("", False, True, here, None, True), ("", False, True, here, them, True),
            ("", False, True, here, "{", True), ("", True, False, here, None, True),
            ("1", True, False, here, None, False), ("1", True, False, None, None, False), ("", True, True, here, None, False),
            ("", False, False, None, us, False)]:
        environ["HERMES_LAUNCHER_SPAWNED"] = mark
        monkeypatch.setattr("gateway.session_cron.owner_for_home", lambda _home, chats=chats: chats or None)
        monkeypatch.setattr("agent_runtime.launcher_supervision.eternia_is_open", lambda opened=opened: opened)
        for file, text in ((account, says), (outside, names)):
            file.unlink(missing_ok=True)
            if text:
                file.write_text(text, encoding="utf-8")
        assert (account_left.account_left_refusal() is not None) is refused, (mark, chats, opened, says, names)

    # A read that meets Eternia's replace of the file is made again; one that goes on failing is not taken for a yes.
    account.write_text(here, encoding="utf-8")
    environ["HERMES_LAUNCHER_SPAWNED"], read = "1", Path.read_text
    for fails, refused in ((2, False), (9, True)):
        left = [None] * fails
        monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: _busy() if self == account and left and not left.pop() else read(self, *a, **k))
        assert (account_left.account_left_refusal() is not None) is refused, fails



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
    answer = plugin.refuse_tool_call(tool_name="read_file", args={}, session_id="bg_1a2b3c")
    assert answer["action"] == "block" and answer["message"].startswith(side_runs.SIDE_RUN_REFUSED)
