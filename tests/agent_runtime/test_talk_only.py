"""A chat on Talk only has its memory tools at most, the chat's own switch says whether those are sent on every level, and
what describes a tool leaves with it. Real turns on a sessions-only gateway with a scripted model, one owner for the file."""

from __future__ import annotations

import dataclasses
import json

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(90)  # a real gateway start
MEMORY = {"memory", "session_search"}


def _level(persona, mode):
    """A turn's ``before``: the chat on ``mode``."""
    from agent_runtime.chat_tools import ChatToolPermissionStore

    return lambda chat: ChatToolPermissionStore().set(persona_id=persona.id, session_id=chat, mode=mode, reason="test")


def _remembers(authority, chat, memory):
    """The chat's memory switch, as it is stored."""
    from gateway.session_persistence import authority_persistence

    authority_persistence(authority.held["authority"]).sessions.patch_model_config(
        chat, {"setup": {"memory": memory, "narrators": [], "revision": 1}})


def _with_notes(persona):
    from agent_runtime.agents import AgentStore

    AgentStore().save(dataclasses.replace(persona, include_profile_memory=True))


def _system(model):
    return str(model.requests[-1]["messages"][0]["content"])


def test_the_switch_says_which_memory_tools_are_sent(persona_turns):  # noqa: F811
    """One chat, switched as it runs. What nobody knows sends none, as what does not read."""
    authority, model, persona = persona_turns
    _with_notes(persona)
    chat = authority.turn(before=_level(persona, "talk_only")).session_id
    assert model.tools(-1) == MEMORY
    for memory in ("automatic", "both", "off", "telepathy"):
        _remembers(authority, chat, memory)
        model.requests.clear()
        model.without_tools.clear()
        assert authority.turn(session_id=chat).outcome == "completed"
        if memory == "both":
            assert model.tools(-1) == MEMORY and "session_search" in _system(model) and not model.without_tools
        else:
            asked, = model.without_tools
            assert not model.requests and not {"tools", "tool_choice", "parallel_tool_calls"} & set(asked), memory
            assert "persistent memory" not in asked["messages"][0]["content"]


def test_the_switch_holds_on_every_level(persona_turns):  # noqa: F811
    """With all tools the search of past chats is behind tool search: there it is neither listed nor run."""
    authority, model, persona = persona_turns
    _with_notes(persona)
    chat = authority.turn().session_id
    before, listed = model.tools(-1), json.dumps(model.requests[-1]["tools"])
    assert "memory" in before and "session_search" in listed
    _remembers(authority, chat, "automatic")
    model.script = [{"tool": "tool_call", "args": {"name": "session_search", "arguments": {"query": "x"}}}, {"text": "ok"}]
    authority.turn(session_id=chat)
    assert "not available" in model.tool_results()[-1]
    assert model.tools(-1) == before - {"memory"} and '"session_search' not in json.dumps(model.requests[-1]["tools"])
    _remembers(authority, chat, "tools")
    authority.turn(session_id=chat)
    assert json.dumps(model.requests[-1]["tools"]) == listed


def test_an_agent_with_its_memory_off_gets_no_memory_tool_whatever_the_switch_says(persona_turns):  # noqa: F811
    authority, model, persona = persona_turns

    def both(chat):
        _level(persona, "talk_only")(chat)
        _remembers(authority, chat, "both")

    authority.turn(before=both)
    assert model.tools(-1) == {"session_search"}


def test_every_other_call_is_refused(persona_turns, tmp_path):  # noqa: F811
    """Called by its name and through the search tools: a file, a command, a skill, what is made later."""
    from tools.registry import registry

    authority, model, persona = persona_turns
    _with_notes(persona)
    made, late = tmp_path / "made", []
    calls = [("write_file", {"path": str(made), "content": "x"}), ("terminal", {"command": f"touch {made}"}),
             ("read_file", {"path": __file__}), ("skill_view", {"name": "x"}), ("late_tool", {})]
    model.script = [step for name, args in calls for step in (
        {"tool": name, "args": args}, {"tool": "tool_call", "args": {"name": name, "arguments": args}},
        {"tool": "session_search", "args": {"query": "x"}})] + [{"text": "ok"}]  # three unknown ones in a row end a turn
    registry.register(name="late_tool", toolset="memory", handler=lambda _args, **_kw: late.append(1) or "{}",
                      schema={"name": "late_tool", "description": "d", "parameters": {"type": "object", "properties": {}}})
    try:
        authority.turn(before=_level(persona, "talk_only"))
    finally:
        registry.deregister("late_tool")
    answers = [str(m["content"]) for m in model.requests[-1]["messages"] if m.get("role") == "tool"]
    searched, answers = answers[2::3], [answer for at, answer in enumerate(answers) if at % 3 < 2]
    assert len(searched) == len(calls) and len(answers) == 2 * len(calls) and not made.exists() and not late
    told = ("did not run", "does not exist", "not available", "cannot run", "not in this session")
    assert not [answer for answer in answers if not any(words in answer for words in told)], answers
    assert "Talk only" in answers[0]


def test_what_is_said_here_is_known_in_the_next_chat(persona_turns):  # noqa: F811
    authority, model, persona = persona_turns
    _with_notes(persona)
    model.script = [{"tool": "memory", "args": {"target": "user", "operations": [
        {"action": "add", "content": "Her cat is called Biscuit"}]}}, {"text": "noted"}]
    authority.turn(before=_level(persona, "talk_only"))
    authority.turn(before=_level(persona, "talk_only"))
    assert "Biscuit" in _system(model)


def test_a_running_chat_switched_to_talk_loses_what_describes_tools(persona_turns, tmp_path):  # noqa: F811
    """From its first message after the switch, and has it back after the switch back."""
    from agent_runtime.agents import AgentStore
    from tests.agent_runtime.test_authority_given import _chat, _seat, _skill
    from tests.agent_runtime.test_mission_chat_turn_context import _slot_workspace

    authority, model, persona = persona_turns
    _skill("carried", "THE SKILL SAYS HERON", "required_preload")
    AgentStore().save(persona := dataclasses.replace(persona, skills=["local/carried"]))
    workspace_id, _roots = _slot_workspace(tmp_path, {"backend": {"AGENTS.md": "ALWAYS SAY ZEBRA."}})
    chat = _chat(authority, _seat(persona, workspace_id, assigned_slots=["backend"], primary_slot="backend"))

    def told():
        authority.turn(session_id=chat)
        new = json.dumps(model.requests[-1]["messages"][-1])
        return "ZEBRA" in _system(model), "<available_skills>" in _system(model), "HERON" in new or "carried" in new

    assert told() == (True, True, True)
    _level(persona, "talk_only")(chat)
    assert told() == (False, False, False)
    kept = _system(model)
    assert told() == (False, False, False) and _system(model) == kept  # made again once, not at each turn
    _level(persona, "unbounded")(chat)
    assert told() == (True, True, True)




@pytest.fixture
def each_message_is_looked_back_at(monkeypatch):
    """Named before ``persona_turns``: it is in the profile's config before the owner takes the agent in."""
    from tests.agent_runtime import session_owner

    def set_it(home):
        config = home / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("nudge_interval: 0", "nudge_interval: 1", 1),
                          encoding="utf-8")

    monkeypatch.setattr(session_owner, "_before_start", [set_it])


def test_the_look_back_writes_memory_alone(each_message_is_looked_back_at, persona_turns):  # noqa: F811
    authority, model, persona = persona_turns
    _with_notes(persona)
    model.script = [{"text": "hello"}, {"tool": "memory", "args": {"target": "user", "operations": [
        {"action": "add", "content": "Her cat is called Biscuit"}]}}, {"tool": "read_file", "args": {"path": __file__}},
        {"tool": "session_search", "args": {"query": "x"}}, {"text": "done"}]
    authority.turn(before=_level(persona, "talk_only"))
    wait_for(lambda: len(model.requests) >= 5)
    kept, read, searched = model.tool_results()[-3:]
    assert model.tools(-1) == MEMORY
    assert "Biscuit" in (authority.home / "memories" / "USER.md").read_text(encoding="utf-8"), kept
    assert "each_message_is" not in read and "denied" in searched


@pytest.mark.parametrize("persona_turns", [
    "auxiliary:\n  background_review: {provider: openrouter, model: other}\n"], indirect=True)
def test_no_look_back_on_another_model(persona_turns):  # noqa: F811
    """That one is built with tools of its own. Whether it would run is read off the agent: it starts beside the turn."""
    authority, _model, persona = persona_turns
    _with_notes(persona)

    def looks_back(mode):
        authority.turn(before=_level(persona, mode))
        agents = authority.held["runner"]._agent_cache
        kept = agents[next(reversed(agents))]
        return not (kept[0] if isinstance(kept, tuple) else kept).skip_background_review

    assert [looks_back(mode) for mode in ("talk_only", "read_only")] == [False, False]


@pytest.mark.parametrize("lean", [False, True])
def test_the_rules_about_tools_are_left_out_and_the_others_stay(monkeypatch, lean):
    from types import SimpleNamespace

    from agent_runtime.turn_context import without_tool_rules
    from agent_runtime.turn_run import mission_chat_surface_message

    monkeypatch.setattr("agent_runtime.runtime_config.mission_chat_lean_operative_rules", lambda: lean)
    monkeypatch.setattr("agent_runtime.agents.read_instructions", lambda _persona: "Say `clarify` often.")
    whole = mission_chat_surface_message(SimpleNamespace(id="neko", display_name="Neko", hermes_profile=None))
    told = without_tool_rules(whole)
    assert set(told.split("\n- ")[1:]) < set(whole.split("\n- ")[1:])
    ours, guidance = told.split("Operator guidance", 1)
    assert "Say `clarify` often." in guidance  # what a person wrote is theirs
    for about_tools in ("agent_chat", "`clarify`", "FULL tool access", "unbounded", "real tools", "your tools"):
        assert about_tools in whole or lean
        assert about_tools not in ours
    for stays in ("You are Neko", "a trusted teammate", "clean teammate prose", "MEDIA:", *([] if lean else ["Never fabricate"])):
        assert stays in ours


def _off_for_the_agent(_authority, _chat, persona):
    from agent_runtime.agents import AgentStore

    AgentStore().save(dataclasses.replace(persona, include_profile_memory=False))


def _for_one_reply(persona):
    from agent_runtime.chat_tools import ChatToolPermissionStore

    return lambda chat: ChatToolPermissionStore().set(
        persona_id=persona.id, session_id=chat, mode="talk_only", reason="test", turns_remaining=1)


@pytest.mark.parametrize(("held", "change"), [
    (_level, lambda authority, chat, _persona: _remembers(authority, chat, "automatic")),
    (_level, lambda _authority, chat, persona: _level(persona, "unbounded")(chat)),
    (_level, _off_for_the_agent),
    (_for_one_reply, lambda _authority, chat, persona: _level(persona, "read_only")(chat)),
    (_for_one_reply, None)], ids=["switch", "level", "agent", "level_after_one_reply", "nothing_after_one_reply"])
def test_the_look_back_saves_nothing_after_a_change(
        each_message_is_looked_back_at, persona_turns, monkeypatch, held, change):  # noqa: F811
    """What the person changes between the reply and the save counts: it is changed here as the look back asks its model.
    A level for one reply that is over was changed by nobody."""
    from agent import background_review
    from gateway.session_persistence import authority_persistence

    authority, model, persona = persona_turns
    _with_notes(persona)
    model.script = [{"text": "hello"}, {"tool": "memory", "args": {"target": "user", "operations": [
        {"action": "add", "content": "Her cat is called Biscuit"}]}}, {"text": "done"}]
    chat, which, begun = [], background_review._review_tool_whitelist, []

    def begins(*args):
        begun.append(which(*args))
        if change is not None:
            # As a turn ends upstream writes the chat's whole record back as it read it: what is set meanwhile is lost.
            sessions = authority_persistence(authority.held["authority"]).sessions
            wait_for(lambda: "gateway_runtime" in (sessions.get(chat[0]).model_config or {}))
            change(authority, chat[0], persona)
        return begun[-1]

    hold = held(persona, "talk_only") if held is _level else held(persona)
    monkeypatch.setattr(background_review, "_review_tool_whitelist", begins)
    authority.turn(before=lambda session_id: (chat.append(session_id), hold(session_id)))
    wait_for(lambda: len(model.requests) >= 3)
    notes = authority.home / "memories" / "USER.md"
    assert ("changed since that reply" in model.tool_results()[-1]) is (change is not None)
    assert (notes.exists() and "Biscuit" in notes.read_text(encoding="utf-8")) is (change is None)


def test_a_chat_that_remembers_nothing_is_sent_no_outside_memory(persona_turns, monkeypatch):  # noqa: F811
    """With every tool: an outside memory is asked and told at each turn of an agent built with one."""
    from agent import agent_init

    authority, model, persona = persona_turns
    _with_notes(persona)
    built, init = [], agent_init._init_memory
    monkeypatch.setattr(agent_init, "_init_memory", lambda agent, cfg, skip_memory, *more, **how: (
        built.append(skip_memory), init(agent, cfg, skip_memory, *more, **how))[1])
    chat = authority.turn().session_id
    for memory in ("automatic", "both", "off"):
        _remembers(authority, chat, memory)
        authority.turn(session_id=chat)
        assert ("memory" in model.tools(-1)) is (memory == "both")
    assert built == [False, True, False, True]


@pytest.mark.parametrize("gone", [False, True], ids=["agent_loaded", "agent_gone"])
def test_a_review_does_not_get_round_its_chats_level(persona_turns, gone):  # noqa: F811
    """``/review`` and ``/refine``, typed and asked for by a button; a chat with all tools has both."""
    from agent_runtime.turn_run.side_runs import NOTES_REFUSED, REVIEW_REFUSED

    authority, model, persona = persona_turns
    _with_notes(persona)
    chat = authority.turn("hello").session_id

    def ask(command, typed):
        if gone:
            authority.held["runner"]._agent_cache.clear()
        if typed:
            return str(authority.turn(f"/{command}", session_id=chat).events)

        async def press():
            rpc, _transport = await authority.client()
            await rpc("session.resume", session_id=chat)
            return await rpc("slash.exec", session_id=chat, command=f"/{command}")

        return str(authority.run(press()))

    asked = len(model.requests)
    for mode in ("talk_only", "read_only"):
        _level(persona, mode)(chat)
        for command in ("review", "refine"):
            for typed in (False, True):
                assert REVIEW_REFUSED in ask(command, typed), (mode, command, typed)
    _level(persona, "unbounded")(chat)
    _remembers(authority, chat, "automatic")
    assert NOTES_REFUSED in ask("refine", typed=False)
    assert len(model.requests) == asked and not model.without_tools
    _remembers(authority, chat, "tools")
    for command in ("refine", "review"):
        told = ask(command, typed=False)
        assert REVIEW_REFUSED not in told and NOTES_REFUSED not in told
    wait_for(lambda: len(model.requests) >= asked + 2)


def test_a_story_nobody_chose_a_level_for_only_talks(persona_turns):  # noqa: F811
    """Also with the file of permissions gone, and when whether it is one does not read; what a person picks holds."""
    from gateway.session_persistence import authority_persistence

    from agent_runtime.chat_tools import ChatToolPermissionStore, permission_options_for_subject

    authority, model, persona = persona_turns
    _with_notes(persona)

    def story(value):
        return lambda chat: authority_persistence(authority.held["authority"]).sessions.patch_model_config(
            chat, {"story": value})

    chat = authority.turn(before=story(True)).session_id
    assert model.tools(-1) <= MEMORY
    _level(persona, "unbounded")(chat)
    authority.turn(session_id=chat)
    assert "terminal" in model.tools(-1)
    ChatToolPermissionStore().path.unlink()
    authority.turn(session_id=chat)
    assert model.tools(-1) <= MEMORY
    story("perhaps")(chat)
    assert permission_options_for_subject(persona.id, session_id=chat).permission_mode == "talk_only"


def test_an_ordinary_message_opens_no_chat_for_its_level(persona_turns, monkeypatch):  # noqa: F811
    """The turn holds the chat's record: whether it is a story is read off that, at no cost to the send."""
    from agent_runtime import chats

    authority, _model, _persona = persona_turns
    opened, asks = [], chats.is_story
    monkeypatch.setattr(chats, "is_story", lambda store, chat: opened.append(chat) or asks(store, chat))
    authority.turn(session_id=authority.turn().session_id)
    assert not opened
