"""What a story may read and who may find it are kept apart both ways: an agent's searches and lists, a request to another
agent, a shared workspace, a schedule, the calls that hand words on, its saved notes and the chat's context. It never is
its agent's own chat."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from types import SimpleNamespace

import pytest

from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests.agent_runtime.asking_agent import asker, recorded_owner, teammates  # noqa: F401  (fixtures)
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_agent_recall_by_account import MINE, OTHER, SECRET, _asks, _tool, chats  # noqa: F401  (fixture)
from tests.agent_runtime.test_memory_off_is_off import NOTES, _noted, _write_notes


def _told(answer):
    return str({key: value for key, value in answer.items() if key not in ("query", "error")})


def test_a_story_and_the_other_chats_know_nothing_of_each_other(chats):  # noqa: F811
    """Each call reads the store anew, as after a restart."""
    from tests.agent_runtime.persona_instance_mint import mint_instance

    agent, store, chat = chats
    story = chat("1", MINE, SECRET, story=True)
    mine, operators = chat("2", MINE, "lighthouse"), chat("3", None, "lighthouse")
    another = "persona_chat_another_000000000001"
    store.sessions.create(NewSession(session_id=another, source="gui", model_config={
        "client_scope": MINE, "persona_id": "neko", "persona_instance_id": mint_instance("nora").id, "mission_chat_root_id": another}))
    store.sessions.create(NewSession(session_id="local-branch", source="gui", parent_session_id=story,
                                     model_config={"_branched_from": story}))
    store.messages.append("local-branch", NewMessage(role="user", content=f"{SECRET} again"))
    for who, sid in ((mine, story), (operators, story), (another, story), (chat("4", OTHER, "hello"), story), (mine, "local-branch")):
        for way, answer in _asks(agent, store, who, sid, SECRET).items():
            assert SECRET not in _told(answer) and sid not in _told(answer), (who, sid, way)

    for who, sid in ((story, mine), (story, operators), ("local-branch", mine)):
        for way, answer in _asks(agent, store, who, sid, "lighthouse").items():
            assert "lighthouse" not in _told(answer) and sid not in _told(answer), (who, sid, way)
    for who in (story, "local-branch"):
        found = _tool("session_search", {"session_id": who}, who, db=store, persistence=store)
        assert found["success"] and SECRET in str(found)
    assert not _tool("session_search", {"session_id": story}, "local-branch", db=store, persistence=store)["success"]


def test_a_story_that_does_not_read_is_treated_as_one(chats):  # noqa: F811
    from agent_runtime.chat_settings import in_a_story

    _agent, store, chat = chats
    operators, damaged, plain = chat("1", None, "hello"), chat("2", MINE, SECRET, story=True), chat("3", None, "harbour")
    store.sessions.create(NewSession(session_id="local-orphan", source="gui", model_config={"_branched_from": "gone"}))
    store.messages.append("local-orphan", NewMessage(role="user", content=SECRET))
    with sqlite3.connect(store.scope.profile_dir / "state.db", timeout=20) as db:
        db.execute("UPDATE sessions SET model_config='{\"story\": tr' WHERE id=?", (damaged,))
        db.execute("UPDATE sessions SET model_config='{not json' WHERE id=?", (plain,))
    assert in_a_story(damaged) and in_a_story("local-orphan") and not in_a_story(operators) and not in_a_story("never-saved")

    def found(word):
        return {row["session_id"] for row in _tool("session_search", {"query": word}, operators, db=store, persistence=store)["results"]}

    assert found(SECRET) == set() and found("harbour") == {plain}


def _make_a_story(asker):  # noqa: F811
    from contextlib import closing

    from tests.agent_runtime.chat_seed import chat_store

    with closing(chat_store(asker.home)) as db:
        db.sessions.patch_model_config(asker.root, {"story": True})


def test_a_story_asks_no_other_agent(asker, teammates):  # noqa: F811
    from agent_runtime.agent_requests import note_far_request
    from agent_runtime.agent_requests import SendRefused
    from agent_runtime.turn_run import STORY_STAYS_HERE

    _make_a_story(asker)
    refused = asker.send(message=SECRET)
    assert (refused["error"], refused["error_kind"]) == (STORY_STAYS_HERE, "asked_from_a_story")
    with pytest.raises(SendRefused):
        note_far_request("d1", {"persona_id": "dev"}, sender_root=asker.root, message=SECRET, title=None, notify_operator=False)
    assert asker.sent_nothing()


def test_a_story_is_not_shared_into_a_workspace(tmp_path, monkeypatch):
    from agent_runtime.shared_chats import workspace_chat_export as export
    from agent_runtime.workspaces import SlotRefused
    from tests._downstream.state_db_scope import open_test_store

    monkeypatch.setattr(export.ChatHome, "require_publish", lambda *_a: None)
    monkeypatch.setattr(export, "chats_writer", lambda _home: pytest.fail("its words were on their way") if begun else None)
    begun, db = False, open_test_store(db_path=tmp_path / "state.db")
    try:
        db.sessions.create(NewSession(session_id="chat_1", source="harness", model_config={"story": True}))
        with pytest.raises(SlotRefused, match="stays in it") as refused:
            export.share_workspace_chat("ws", "chat_1", True, session_db=db)
        assert refused.value.reason == "chat_is_a_story" and export.load_cursor("ws", "chat_1") is None
        # One that was shared while nobody had written in it.
        export._write_cursor(export.home_of("ws"), "chat_1", {"last_id": 0, "seq": 0, "shared": True, "session_id": "chat_1"})
        begun = True
        with pytest.raises(SlotRefused):
            export.export_session("ws", "chat_1", db)
    finally:
        db.close()


def test_a_story_sets_a_schedule_for_itself_alone(chats, monkeypatch):  # noqa: F811
    from agent_runtime.turn_run import STORY_STAYS_HERE
    from agent_runtime.work_schedules import schedule_store, schedule_tool

    agent, _store, chat = chats
    story, older = chat("1", MINE, SECRET, story=True), chat("2", MINE, "hello")
    monkeypatch.setattr(schedule_tool, "_calling_agent", lambda: agent)
    monkeypatch.setattr("agent_runtime.devices.turn_is_on_own_account", lambda _asker: True)
    armed = []
    monkeypatch.setattr("agent_runtime.work_schedules.schedule_ops.execute", lambda _op, params, **_: armed.append(params) or {})
    monkeypatch.setattr(schedule_store, "load_one", lambda key: SimpleNamespace(
        chat_id=older, armed_by=f"tool:schedule_manage:{agent}") if key == "older" else None)

    def arm(key="k", instance=agent, **args):
        return json.loads(schedule_tool.handle_schedule_manage(
            {"action": "arm", "key": key, "persona_instance_id": instance, "prompt": SECRET,
             "trigger": {"kind": "every", "minutes": 30}, **args}, session_id=story))

    for out in (arm(instance="personainst_dev"), arm(where="new_instance"), arm(key="older"), arm(run_task={"task_id": "t1"})):
        assert out.get("detail") == STORY_STAYS_HERE, out
    assert arm(chat_id=older)["error"] == "schedule_invalid" and armed == []
    arm()
    assert [params["chat_id"] for params in armed] == [story]


def test_the_context_shows_no_notes_for_a_story(chats):  # noqa: F811
    """The chat's context says what its turn is sent."""
    from hermes_cli.profiles import create_profile, get_profile_dir

    from agent_runtime.agents import AgentStore
    from agent_runtime.prompt_observability import mission_chat_prompt_observability

    agent, _store, chat = chats
    create_profile("neko", no_alias=True, no_skills=True)
    _write_notes(get_profile_dir("neko"))
    persona = dataclasses.replace(AgentStore().get("neko"), include_profile_memory=True)

    def sent(session):
        row = mission_chat_prompt_observability(persona=persona, persona_instance_id=agent, session_id=session)
        return {file["name"] for file in row["context_files"] if file.get("prompt_included")} & set(NOTES)

    assert sent(chat("1", MINE, "hello")) == set(NOTES) and sent(chat("2", MINE, "hello", story=True)) == set()


def test_a_story_hands_no_words_on(chats, monkeypatch):  # noqa: F811
    """Asked of each tool call, in a turn or after one: nobody offers the look back or ``/refine`` another list."""
    from hermes_constants import get_hermes_home

    from agent_runtime.turn_run import STORY_STAYS_HERE, story_call_refusal

    _agent, store, chat = chats
    plain, story = chat("1", MINE, "hello"), chat("2", MINE, SECRET, story=True)
    store.sessions.create(NewSession(session_id="local-helper", source="subagent", model_config={"_delegate_from": story}))
    monkeypatch.setattr("agent_runtime.agents.profile_personas", lambda home: [home] if home == get_hermes_home() else [])
    out = ("memory", "skill_manage", "work_row", "cronjob_manage", "kanban_comment", "launcher_messaging_composer_send",
           "launcher_agent_chat_send", "launcher_work_task_add")
    for name in out:
        assert story_call_refusal(name, story) == story_call_refusal(name, "local-helper") == STORY_STAYS_HERE, name
        assert story_call_refusal(name, plain) is None, name
    assert {story_call_refusal(name, story) for name in ("terminal", "session_search", "launcher_calendar_navigate")} == {None}


@pytest.mark.timeout(60)  # a real gateway start
def test_a_storys_turn_is_sent_no_notes_and_writes_none(persona_turns, monkeypatch):  # noqa: F811
    """On a real session owner: its requests, the opening in them, and what its agent may call."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.turn_run import STORY_STAYS_HERE
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.placed_agent import rpc as call

    authority, model, persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", str(authority.home.parent.parent))
    _write_notes(authority.home)
    persona = dataclasses.replace(persona, include_profile_memory=True)
    AgentStore().save(persona)
    agent = mint_instance(persona.id).id

    def begun(**facts):
        async def go(session_id):
            rpc, _ = await authority.client()
            await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=agent, client_scope=MINE)
            for _again in range(2):  # an answer that was lost
                reply = call("runtime.persona.chat.begin", {"session_id": session_id, "client_scope": MINE, **facts})
                assert "result" in reply, reply
        return go

    def asked(**facts):
        model.requests.clear()
        turn = authority.turn("hello", before=begun(**facts))
        assert turn.outcome == "completed"
        names = {(tool.get("function") or tool)["name"] for tool in model.requests[0].get("tools") or ()}
        return _noted(json.dumps(model.requests)), names & {"memory", "skill_manage"}

    notes, tools = asked(opening="Good morning.")
    assert notes == set(NOTES) and "memory" in tools

    model.script = [{"tool": "memory", "args": {"action": "add", "target": "memory", "content": SECRET}},
                    {"tool": "work_row", "args": {"op": "done", "task_id": "T", "result": SECRET}}, {"text": "ok"}]
    assert asked(story=True, opening="You wake in a tent.") == (set(), set())
    assert STORY_STAYS_HERE in str(model.tool_results())
    assert SECRET not in (authority.home / "memories" / "MEMORY.md").read_text(encoding="utf-8")
    said = [(m["role"], "tent" in str(m["content"])) for m in model.requests[0]["messages"] if m["role"] != "system"]
    assert said == [("assistant", True), ("user", False)]
