"""An owner's first chat can be written in before the engine warms up and the tool servers are looked for."""

from __future__ import annotations

import asyncio
import threading
import types

import pytest
from agent_runtime.chat_binding import acting_account
from agent_runtime.mcp.admission.start_search import START_SEARCHES
from agent_runtime.serve.lifecycle import chats_first
from agent_runtime.serve.lifecycle.chats_first import CHATS, open_the_chats_before_the_engine
from agent_runtime.vocabulary import forget_rebind
from hermes_constants import hermes_home_key


@pytest.fixture
def start(monkeypatch):
    """Upstream's two functions, held, and what happened in which order."""
    happened = []

    class Gateway:
        def __init__(self, sessions_only):
            self._sessions_only = sessions_only

        async def _warm_turn_prerequisites(self):
            happened.append("engine")

    runtime = types.SimpleNamespace(publish_gateway_runtime_ready=lambda runner: happened.append("line"))
    monkeypatch.setattr(acting_account, "first_reached", happened.append)
    CHATS.reset()
    open_the_chats_before_the_engine(runtime, Gateway)
    assert acting_account.first_reached != happened.append
    yield types.SimpleNamespace(gateway=Gateway, runtime=runtime, happened=happened)
    CHATS.reset()
    START_SEARCHES.reset()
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
    START_SEARCHES.begin({hermes_home_key(): lambda: start.happened.append("tools") or looked.set()}, when=CHATS.when_open)
    asyncio.run(_the_start(start, True))
    # MUTATION: begin at once and the engine or the tools come first.
    assert looked.wait(5) and start.happened[:2] == ["line", "can send"] and set(start.happened[2:]) == {"engine", "tools"}


def test_a_full_gateway_warms_its_engine_at_once(start):
    asyncio.run(_the_start(start, False))
    assert start.happened == ["engine", "line", "can send"]


def test_it_gets_ready_when_nobody_opens_a_chat(start, monkeypatch):
    monkeypatch.setattr(chats_first, "A_CHAT_WITHIN_S", 0.1)
    asyncio.run(_the_start(start, True, a_chat=False))
    assert start.happened == ["line", "engine"]


def test_a_start_that_never_opens_its_chats_gets_ready_all_the_same(start, monkeypatch):
    monkeypatch.setattr(chats_first, "WAITS_S", 0.05)
    # MUTATION: leave the timer out and it waits for good.
    asyncio.run(asyncio.wait_for(start.gateway(True)._warm_turn_prerequisites(), 5))
    assert start.happened == ["engine"]


def test_a_stop_before_the_chats_open_begins_no_search(start):
    START_SEARCHES.begin({hermes_home_key(): lambda: start.happened.append("tools")}, when=CHATS.when_open)
    START_SEARCHES.stop()
    CHATS.opened()
    assert START_SEARCHES.ended(0) and not START_SEARCHES._threads and start.happened == []
