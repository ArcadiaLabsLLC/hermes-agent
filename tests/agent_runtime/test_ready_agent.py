"""A new chat's agent is built before its first message, with what that message's own turn would give it, and nobody
sees anything of it (``agent_runtime.turn_run.ready_agent``, over a real session owner)."""

from __future__ import annotations

import asyncio
import dataclasses
import threading
import types
import uuid

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_policy import _Eternia
from tests.agent_runtime.test_authority_turn_requester import _owner

pytestmark = pytest.mark.timeout(60)  # a real gateway start and up to five turns
ONE_AGENT = True
MINE, OTHER = "a" * 64, "b" * 64
PLUGIN = "plugin.eternia-harness."
PAGE = {"name": "eternia_open_page", "method": "launcher.page.open", "description": "Open a page in Eternia.",
        "parameters": {"type": "object", "properties": {}}, "reach": "pairedDevice", "always_loaded": True}


@pytest.fixture
def eternia(persona_turns, monkeypatch):  # noqa: F811
    """Eternia signed in as ``MINE``: ``new()`` makes a chat with its box on screen, ``send(chat)`` is its message,
    ``kept(chat)`` the agent the gateway holds for it and ``built`` each chat an agent was built for."""
    from agent_runtime.app_functions import launcher_app_functions
    from agent_runtime.turn_run import operator_agent_build
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, _persona = persona_turns
    launcher_app_functions._reset_for_tests()  # the tool registry is new for each test, what it was told before is not
    authority.identity = _owner()
    seat = mint_instance("neko").id
    world = types.SimpleNamespace(authority=authority, model=model, built=[], hold=None, seat=seat)
    build = operator_agent_build.build_agent

    def counted(factory, **kwargs):
        world.built.append(kwargs["session_id"])
        if world.hold is not None:
            world.hold.wait(20)
        return build(factory, **kwargs)

    monkeypatch.setattr(operator_agent_build, "build_agent", counted)
    owner = authority.held["authority"]

    async def connect(account=MINE):
        window = _Eternia({})  # answers nothing: no turn here calls a function
        window.rpc, window.loop = (await authority.client(window))[0], asyncio.get_running_loop()
        if account is not None:
            await window.rpc(PLUGIN + "chat_owner.acting", client_scope=account)
        return window

    async def make(shown, account):
        window = await connect(account)
        chat = (await window.rpc("session.create", request_id=uuid.uuid4().hex, source="gui",
                                 follow_profile_config=True))["session_id"]
        await window.rpc(PLUGIN + "chat_owner.stamp", session_id=chat, persona_instance_id=seat,
                         client_scope=account or MINE)
        if shown:
            window.token = (await window.rpc(PLUGIN + "app_functions.declare", session_id=chat, tools=[PAGE]))["token"]
        return chat, window

    def kept(chat):
        entry = owner.runner._agent_cache.get(owner.sessions[chat].route)
        return entry[0] if entry else None

    world.connect, world.kept, world.owner = connect, kept, owner
    world.new = lambda shown=True, account=MINE: authority.run(make(shown, account))
    world.send = lambda chat, **sent: authority.turn("hello", session_id=chat, **sent)
    return world


def _reach(agent):
    """All an agent may do: its tools as the model is told of them, and those it is refused."""
    return (agent.tools, sorted(agent.valid_tool_names), agent._eternia_blocked, sorted(agent.enabled_toolsets or ()),
            sorted(agent.disabled_toolsets or ()), agent.model, agent.provider, agent.base_url, agent.max_iterations)


def test_a_new_chats_agent_is_ready_before_its_message(eternia):
    """The security half: its reach is the one a turn's own agent has."""
    from agent_runtime.chats import chat_in
    from agent_runtime.turn_run import read_turn_facts
    from gateway.session_persistence import authority_persistence

    chat, window = eternia.new()
    wait_for(lambda: eternia.kept(chat), 20, what="the agent of the new chat")
    ready, store = eternia.kept(chat), authority_persistence(eternia.owner)

    asked = [(event.get("params") or {}).get("type") for event in window.events]
    assert set(asked) <= {"session.info"}, asked
    assert eternia.model.requests == [] and store.admissions.list(session_id=chat, pending_only=False) == []
    assert chat_in(store, chat).root["message_count"] == 0

    async def left():
        return (await window.rpc("session.resume", session_id=chat))["message_count"]

    assert eternia.authority.run(left()) == 0

    mine = eternia.send(chat)
    assert mine.outcome == "completed" and eternia.kept(chat) is ready and eternia.built == [chat]
    assert PAGE["name"] in eternia.model.tools(-1)

    usual, _window = eternia.new(shown=False)

    async def declare(chat):
        # A window that answers this chat only as its message goes: the turn builds its own agent.
        _window.token = (await _window.rpc(PLUGIN + "app_functions.declare", session_id=chat, tools=[PAGE]))["token"]

    from agent_runtime.turn_run import ready_agent

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ready_agent, "_is_new", lambda *_args: False)
        eternia.send(usual, before=declare)
    assert eternia.built == [chat, usual]
    assert _reach(ready) == _reach(eternia.kept(usual))


def test_a_silent_window_holds_up_no_turn_and_keeps_its_tools(eternia):
    """It told its functions as it declared, so neither the agent's build nor the turn asks it and waits."""
    chat, window = eternia.new()
    # Kept a moment before the policy gives it its tools; this mark comes last.
    wait_for(lambda: getattr(eternia.kept(chat), "_eternia_ready", None), 20, what="the agent of the new chat")
    assert PAGE["name"] in eternia.kept(chat).valid_tool_names
    assert eternia.send(chat).outcome == "completed" and PAGE["name"] in eternia.model.tools(-1)
    asked = [event["params"]["payload"]["method"] for event in window.events
             if (event.get("params") or {}).get("type") == PLUGIN + "app_function.request"]
    assert asked == []


def test_a_message_sent_meanwhile_waits_for_that_agent(eternia):
    eternia.hold = threading.Event()
    chat, _window = eternia.new()
    wait_for(lambda: eternia.built == [chat], 20, what="the build to begin")
    sent = threading.Thread(target=eternia.send, args=(chat,))
    sent.start()
    wait_for(lambda: eternia.owner.sessions[chat].event_stream.execution, 20, what="the message's turn")
    eternia.hold.set()
    sent.join(30)
    assert eternia.built == [chat] and len(eternia.model.requests) == 1


def test_what_is_changed_before_the_message_holds_for_it(eternia):
    from agent_runtime.agents import AgentStore
    from agent_runtime.chat_tools import ChatToolPermissionStore

    AgentStore().save(dataclasses.replace(AgentStore().get("neko"), include_profile_memory=True))
    home = eternia.authority.home
    (home / "memories").mkdir(exist_ok=True)

    def sent_after(change):
        """The request of a new chat's first message, *change* made once its agent was ready; whether it kept that one."""
        chat, _window = eternia.new()
        wait_for(lambda: eternia.kept(chat), 20, what="the agent of the new chat")
        ready = eternia.kept(chat)
        change(chat)
        eternia.send(chat)
        asked = eternia.model.requests[-1]
        return asked, str(asked["messages"][0]), eternia.kept(chat) is ready

    def configured(old, new):
        config = home / "config.yaml"
        text = config.read_text(encoding="utf-8")
        assert old in text
        config.write_text(text.replace(old, new), encoding="utf-8")

    def offered(asked):
        return {tool["function"]["name"] for tool in asked["tools"]}

    asked, told, same = sent_after(
        lambda _chat: (home / "memories/MEMORY.md").write_text("The garden gate is green.", encoding="utf-8"))
    assert "garden gate" in told and same and "terminal" in offered(asked)

    # Memory switched off is no part of the gateway's own key.
    # MUTATION: leave ``settings_changed`` out and the agent still has its memory.
    _asked, told, same = sent_after(lambda _chat: configured("memory:\n", "memory:\n  memory_enabled: false\n"))
    assert "garden gate" not in told and not same

    asked, _told, _same = sent_after(lambda _chat: configured("test-model", "other-model"))
    assert asked["model"] == "other-model"

    asked, _told, _same = sent_after(lambda chat: ChatToolPermissionStore().set(
        persona_id="neko", session_id=chat, mode="read_only", reason="test"))
    assert "terminal" not in offered(asked)


def test_a_switch_or_a_level_before_the_message_holds_for_it(eternia):
    """The switch is the profile's and the level the chat's; neither is in the settings the agent was built from. The
    gateway's own key names the toolsets kept off, the policy compares the blocked tools."""
    from agent_runtime.chat_tools import ChatToolPermissionStore
    from agent_runtime.chat_tools.bundled_toolsets import write_approval

    home = eternia.authority.home
    home_file = home / "made.txt"

    def tools_after(change):
        chat, _window = eternia.new()
        wait_for(lambda: eternia.kept(chat), 20, what="the agent of the new chat")
        ready = set(eternia.kept(chat).valid_tool_names)
        change(chat)
        eternia.model.script = [{"tool": "write_file", "args": {"path": str(home_file), "content": "x"}}, {"text": "ok"}]
        eternia.send(chat)
        there, _ = home_file.exists(), home_file.unlink(missing_ok=True)
        return "write_file" in ready, "write_file" in eternia.model.tools(-1), there

    assert tools_after(lambda _chat: write_approval(home, "file", mode="revoke")) == (True, False, False)
    assert tools_after(lambda _chat: write_approval(home, "file", mode="grant")) == (False, True, True)
    assert tools_after(lambda chat: ChatToolPermissionStore().set(
        persona_id="neko", session_id=chat, mode="read_only", reason="the chat's level")) == (True, False, False)


def test_nobody_else_gets_one(eternia):
    """Not the operator, not another account on this chat, and not a chat that is written in."""
    chat, _window = eternia.new(shown=False)

    async def ask(account, refused):
        window = await eternia.connect(account)
        await window.rpc(PLUGIN + "app_functions.declare", refused=refused, session_id=chat, tools=[PAGE])
        await asyncio.sleep(0)

    eternia.authority.run(ask(None, False))
    eternia.authority.run(ask(OTHER, True))
    written, window = eternia.new(shown=False)
    eternia.send(written)
    eternia.owner.runner._evict_cached_agent(eternia.owner.sessions[written].route)  # as after an idle hour

    async def again():
        await window.rpc(PLUGIN + "app_functions.declare", session_id=written, tools=[PAGE])
        while eternia_under_way():
            await asyncio.sleep(0.02)

    from agent_runtime.chat_binding import acting_account

    def eternia_under_way():
        return acting_account._LOOKS

    eternia.authority.run(again())
    assert eternia.built == [written] and eternia.kept(written) is None
