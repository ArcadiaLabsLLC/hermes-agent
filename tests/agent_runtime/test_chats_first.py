"""An owner's first chat can be written in before the engine warms up, the tool servers are looked for and what a page only
shows is computed; a message sent then needs only its own share of them."""

from __future__ import annotations

import asyncio
import threading
import time
import types

import pytest
from agent_runtime.chat_binding import acting_account
from agent_runtime.mcp.admission.start_search import START_SEARCHES
from agent_runtime.serve.lifecycle import chats_first
from agent_runtime.serve.lifecycle.chats_first import open_the_chats_before_the_engine
from agent_runtime.serve_process.request_pool import RequestPool
from agent_runtime.vocabulary import forget_rebind, only_shown, stand_back
from hermes_constants import hermes_home_key

pytestmark = pytest.mark.timeout(30)


@pytest.fixture
def happened(monkeypatch):
    """What happened in which order, in an owner of chats that starts."""
    monkeypatch.setattr(stand_back._messages, "start", 0.0)
    monkeypatch.setattr(stand_back._messages, "until", {})
    monkeypatch.setattr(stand_back, "_A_MESSAGE_FOLLOWS_S", 0.05)
    stand_back.start_goes_first()
    yield []
    stand_back.start_ends_in(-1)
    assert START_SEARCHES.ended(5)
    START_SEARCHES.reset()


@pytest.fixture
def start(monkeypatch, happened):
    """Upstream's two functions, held."""
    class Gateway:
        def __init__(self, sessions_only):
            self._sessions_only = sessions_only

        async def _warm_turn_prerequisites(self):
            happened.append("engine")

    runtime = types.SimpleNamespace(publish_gateway_runtime_ready=lambda runner: happened.append("line"))
    monkeypatch.setattr(acting_account, "first_reached", happened.append)
    open_the_chats_before_the_engine(runtime, Gateway)
    assert acting_account.first_reached != happened.append
    yield types.SimpleNamespace(gateway=Gateway, runtime=runtime, happened=happened)
    forget_rebind("agent_runtime.chat_binding.acting_account", "first-chat")


async def _the_start(start, sessions_only, a_chat=True):
    """As upstream does it: the warm-up beside the start, whose last step says that the line is there."""
    runner = start.gateway(sessions_only)
    warm = asyncio.ensure_future(runner._warm_turn_prerequisites())
    await asyncio.sleep(0.05)
    start.runtime.publish_gateway_runtime_ready(runner)
    await asyncio.sleep(0.05)
    if a_chat:
        acting_account.first_reached("can send")
    await asyncio.wait_for(warm, 5)


def test_a_chat_can_be_written_in_before_the_engine_warms(start):
    looked = threading.Event()
    START_SEARCHES.begin({hermes_home_key(): lambda: start.happened.append("tools") or looked.set()})
    asyncio.run(_the_start(start, True))
    # MUTATION: begin at once and the engine or the tools come first.
    assert looked.wait(5) and start.happened == ["line", "can send", "engine", "tools"]


def test_a_full_gateway_warms_its_engine_at_once(start):
    asyncio.run(_the_start(start, False))
    assert start.happened == ["engine", "line", "can send"]


def test_it_gets_ready_when_nobody_opens_a_chat(start, monkeypatch):
    monkeypatch.setattr(chats_first, "A_CHAT_WITHIN_S", 0.1)
    asyncio.run(_the_start(start, True, a_chat=False))
    assert start.happened == ["line", "engine"]


def test_a_start_that_never_opens_its_chats_gets_ready_all_the_same(start, monkeypatch):
    monkeypatch.setattr(stand_back, "START_FIRST_S", 0.05)
    stand_back.start_ends_in(-1)
    stand_back.start_goes_first()
    # MUTATION: wait without the end and it waits for good.
    asyncio.run(asyncio.wait_for(start.gateway(True)._warm_turn_prerequisites(), 5))
    assert start.happened == ["engine"]


def _shown(happened, name):
    with only_shown(name):
        happened.append(name)


def test_what_is_only_shown_waits_for_a_start(happened):
    """And for the message sent with its first chat, whose time it does not lose by that."""
    asked = threading.Thread(target=_shown, args=(happened, "detail"), daemon=True)
    asked.start()
    time.sleep(0.1)
    happened.append("can send")
    stand_back.start_ends_in(0)
    stand_back.message_sent("chat")
    time.sleep(0.15)
    happened.append("its model is asked")
    stand_back.message_reached_its_model("chat")
    asked.join(5)
    assert happened == ["can send", "its model is asked", "detail"]


def test_what_is_only_shown_holds_up_no_other_work(happened):
    """Details, a list of models and limits wait for a start that itself needs the workers of the shared lane."""
    from agent_runtime.rpc_methods.console_operations import _operation
    from agent_runtime.rpc_methods.operator_inspection import _inspect_off_reader
    from agent_runtime.rpc_methods.provider import _only_shown
    from agent_runtime.serve_methods import RpcContext
    from agent_runtime.serve_process.lanes import ArgvLanes

    pool, sink = RequestPool(1), types.SimpleNamespace(emit=lambda frame: happened.append(frame["id"]), gone=False)
    lanes = types.SimpleNamespace(drain_state=None, pool=pool)
    context = RpcContext(caller=None, spawn_reply=lambda build: ArgvLanes._spawn_reply(lanes, sink, build))
    try:
        for each in ("one", "two", "three"):
            _operation(each, {}, context, "runtime.persona.instance.detail", lambda _params: {}, shown=True)
        _inspect_off_reader("models", {}, context, "runtime.operator.conversation.models", lambda _params: {}, shown=True)
        _only_shown("limits", "runtime.provider.usage", context, dict)
        pool.submit(happened.append, "the line").result(5)
        stand_back.start_ends_in(0)
    finally:
        pool.shutdown()
    assert happened == ["the line", *happened[1:]] and {*happened[1:]} == {"one", "two", "three", "models", "limits"}


def test_a_stop_waits_for_no_start(happened):
    pool = RequestPool(1)
    asked, begun = pool.submit_shown(_shown, happened, "detail"), time.monotonic()
    pool.shutdown()
    assert asked.done() and time.monotonic() - begun < 5


def test_the_other_agents_servers_wait_for_a_message_on_its_way(happened):
    stand_back.start_ends_in(-1)
    stand_back.message_sent("chat")
    mine, theirs = threading.Event(), threading.Event()
    START_SEARCHES.begin({hermes_home_key(): mine.set, "another's": theirs.set})
    # Its own agent's: its turn looks for them itself, at once.
    assert not START_SEARCHES.still_connecting(["files"], watched=True) and mine.is_set() and not theirs.wait(0.1)
    stand_back.message_reached_its_model("chat")
    assert theirs.wait(5)


def test_other_agents_models_wait_for_a_message_on_its_way(happened, monkeypatch):
    from agent_runtime.serve.lifecycle import owner_start

    monkeypatch.setattr(owner_start, "_A_FIRST_TURN_LOADS", ("the engine",))
    monkeypatch.setattr(owner_start, "modules_first_turns_loaded", lambda: ("its small parts",))
    monkeypatch.setattr(owner_start, "_what_the_agents_models_need", lambda: ["another's model"])
    monkeypatch.setattr(owner_start, "_load", happened.append)
    stand_back.start_ends_in(-1)
    stand_back.message_sent("chat")
    bootstrap = types.SimpleNamespace(warm_openai_sdk=lambda: None)
    owner_start._load_what_a_first_turn_needs(bootstrap)
    warming = threading.Thread(target=bootstrap.warm_openai_sdk, daemon=True)
    warming.start()
    warming.join(0.3)
    assert happened == ["the engine", "its small parts"]
    stand_back.message_reached_its_model("chat")
    warming.join(5)
    assert happened[2:] == ["another's model"]
