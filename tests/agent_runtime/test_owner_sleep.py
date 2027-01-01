"""The chat owner's listener and the terminal's tidying sleep, and each still hears that it ends."""

from __future__ import annotations

import asyncio
import email.utils
import threading
import time
import urllib.request

import pytest

from agent_runtime.serve.lifecycle import owner_sleep
from hermes_cli import web_server_lifecycle
from tools import terminal_tool

pytestmark = pytest.mark.timeout(20)


@pytest.fixture(autouse=True)
def asleep():
    owner_sleep.sleep_until_told()


def _until(true, seconds=5):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.01)
    return true()


def test_the_listener_sleeps_until_it_is_told_to_end():
    async def app(_scope, _receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"here"})

    def asks(port):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as answer:
            return answer.read(), answer.headers.get_all("date")

    async def serves():
        _config, server = web_server_lifecycle.build_listener_server(app, "127.0.0.1", 0, auth_required=False, lifespan="off")
        _config.load()
        server.lifespan = _config.lifespan_class(_config)
        await server.startup()
        serving, loop, timers = asyncio.create_task(server.main_loop()), asyncio.get_running_loop(), []
        await asyncio.sleep(0)
        with pytest.MonkeyPatch.context() as counting:
            later = loop.call_at
            counting.setattr(loop, "call_at", lambda *a, **k: (timers.append(a), later(*a, **k))[1])
            await asyncio.to_thread(time.sleep, 0.35)
        assert not timers, "nobody asked it anything"
        body, dates = await asyncio.to_thread(asks, server.servers[0].sockets[0].getsockname()[1])
        # MUTATION: make the date once, at the start, and after a day's sleep each answer carries it.
        server.server_state._made_at -= 5
        server.server_state._made = []
        _body, again = await asyncio.to_thread(asks, server.servers[0].sockets[0].getsockname()[1])
        for said in (dates, again):
            assert len(said) == 1 and abs(email.utils.parsedate_to_datetime(said[0]).timestamp() - time.time()) < 5
        assert body == b"here" and not serving.done()
        await asyncio.to_thread(setattr, server, "should_exit", True)
        await asyncio.wait_for(serving, 2)
        await server.shutdown()

    asyncio.run(serves())


def test_the_terminals_tidying_ends_at_once(monkeypatch):
    passes = []
    monkeypatch.setattr(terminal_tool, "_cleanup_inactive_envs", passes.append)
    monkeypatch.setattr(terminal_tool, "_cleanup_thread", None)
    terminal_tool._start_cleanup_thread()
    assert _until(lambda: passes)
    begun = time.monotonic()
    terminal_tool._stop_cleanup_thread()
    assert not terminal_tool._cleanup_thread.is_alive() and time.monotonic() - begun < 2
    assert len(passes) == 1
