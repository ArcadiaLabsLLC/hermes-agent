"""An Episode's turn on a real session authority: its own private chat, its limits judged where the turn runs."""

from __future__ import annotations

import copy

import pytest

from agent_runtime.chat_turn import AuthorityClient
from agent_runtime.lens.trigger import LensForge
from tests.agent_runtime.lens.test_lens_exit_door import T0, _armed, _episode, _monitor
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(180)  # a real gateway start

SCOPE = "a" * 64
its_tools = pytest.mark.parametrize("persona_turns", ["toolsets: [lens, file]\n"], indirect=True)


def _tick(persona_turns, monkeypatch, tmp_path, *, script, **automation):  # noqa: F811
    from agent_runtime.serve_process.lens_session_turn import session_episode_forge
    from agent_runtime.workspaces import ensure_default_scope

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path / "install"))
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr("agent_runtime.serve_process.lens_session_turn._POLL_SECONDS", 0.1)
    ensure_default_scope(boot=True)
    manifest = copy.deepcopy(_monitor(persona_id="neko"))
    manifest["automation"].update(automation)
    store, model.script = _armed(manifest), script
    forge = LensForge(clock=lambda: T0, forge=session_episode_forge(AuthorityClient(authority.held["runner"], authority.loop)))
    return store, forge


@its_tools
def test_an_episode_runs_once_in_a_private_read_only_chat_and_lands_on_its_budget(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    from agent_runtime import chats
    from agent_runtime.install_roots import roots
    from agent_runtime.lens.budget import set_limits, spend_today

    _authority, model, _persona = persona_turns
    store, forge = _tick(persona_turns, monkeypatch, tmp_path,
                         script=[
        {"tool": "tool_call", "args": {"calls": [{"name": "lens_read", "arguments": {"monitor": "status"}}]}},
        {"text": "cpu is hot"}])
    set_limits(store, {"scope": "monitor", "monitor_id": "status", "limits": {"episode_calls": 3}})

    assert forge.tick() == ["budget_spent"] and forge.tick() == []
    receipt = store.receipt(_episode(1).id)
    session_id = receipt["session_id"]
    assert not {"terminal", "write_file", "patch"} & model.tools(0)
    answer = model.tool_results()[0]
    assert "latest" in answer and "error" not in answer, answer  # its own monitor's record, for its own account
    # The rules check, the reading call and the landing: counted in the owner, written here.
    # MUTATION: match the closing call by its whole message again and the landing goes uncounted: 2 calls.
    assert receipt["budget"]["calls_used"] == 3 and spend_today(store, T0) > 212
    assert chats.episode_chat_matches(session_id, "status", None)
    assert chats.chat_owner_refusal(session_id, SCOPE)  # no account's: the operator's alone
    assert list((roots.store_root() / "run_records").iterdir()) == []


@its_tools
def test_an_act_episodes_calls_are_judged_where_the_turn_runs(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    from agent_runtime.lens.store_actions import action_page, answer_proposal

    (tmp_path / "install" / "config.yaml").write_text(
        "agent_runtime:\n  personas:\n    neko:\n      chat_lane_restore_toolsets: [file]\n", encoding="utf-8")
    target = tmp_path / "notes.txt"
    store, forge = _tick(persona_turns, monkeypatch, tmp_path, level="act", actions=["write_file"], script=[
        {"tool": "write_file", "args": {"path": str(target), "content": "hot"}},
        {"tool": "patch", "args": {"mode": "replace", "path": str(target), "old_string": "hot", "new_string": "cold"}},
        {"text": "wrote it"}])

    assert forge.tick() == ["forged"]
    assert target.read_text(encoding="utf-8") == "hot"  # the monitor's rules let the listed call through, and no other
    actions = action_page(store, {"monitor_id": "status"})["actions"]
    assert sorted((a["tool"], a["result"], a["why"]) for a in actions) == [
        ("patch", "proposed", "not_listed"), ("write_file", "ran", None)]

    # The owner approves the proposal: that one call runs, once, in the Episode's own chat.
    [proposed] = [a for a in actions if a["result"] == "proposed"]
    answer_proposal(store, proposed["action_id"], approve=True, now_ms=proposed["created_ms"])
    persona_turns[1].script = [
        {"tool": "patch", "args": {"mode": "replace", "path": str(target), "old_string": "hot", "new_string": "cold"}},
        {"text": "changed it"}]
    assert forge.tick() == ["follow_up_forged"] and target.read_text(encoding="utf-8") == "cold"
    assert "wrote it" in str(persona_turns[1].requests[-1]["messages"])


def test_only_lens_lends_a_lens_turn(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    from agent_runtime.chat_turn import submit_lent_run

    authority, model, _persona = persona_turns
    client = AuthorityClient(authority.held["runner"], authority.loop)
    session_id = authority.turn("hello").session_id
    asked, lent = len(model.requests), {"monitor_id": "status", "act": None, "budget": {
        "token_limit": None, "call_limit": None, "tokens": 0, "calls": 0}}
    receipt = submit_lent_run(client, authority.home, session_id, "read it", submission_id="lens:forged", lens=lent,
                              subject='auth:v1:["eternia-device","ns","phone"]',
                              turn_author={"id": "lens:status", "name": "status", "is_bot": True})
    for _ in range(600):
        if receipt["status"] == "terminal":
            break
        receipt = client.receipt(authority.home, session_id, receipt["admission_id"], include_result=True)
    assert receipt["outcome"] == "failed" and len(model.requests) == asked


@pytest.mark.parametrize("switch, runs_on", [(None, "forge_episode_turn"), ("1", "_forge")])
def test_an_episodes_turn_goes_by_the_switch(monkeypatch, switch, runs_on):
    import threading

    from agent_runtime.lens import trigger
    from agent_runtime.serve_process.background_workers import _start_lens_workers

    monkeypatch.delenv("HERMES_SESSION_OWNER_CHATS", raising=False)
    if switch:
        monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", switch)
    ran, stopped = [], threading.Event()
    stopped.set()
    monkeypatch.setattr("agent_runtime.lens.start_lens_poller", lambda **_: None)
    monkeypatch.setattr("agent_runtime.lens.start_lens_ingress", lambda **_: None)
    monkeypatch.setattr("agent_runtime.lens.poller.lens_shipped", lambda: True)
    monkeypatch.setattr(trigger.LensForge, "run", lambda self, _stop: ran.append(getattr(self.forge, "func", self.forge).__name__))
    _start_lens_workers(stopped)
    for _ in range(50):
        if ran:
            break
        threading.Event().wait(0.1)
    assert ran == [runs_on]
