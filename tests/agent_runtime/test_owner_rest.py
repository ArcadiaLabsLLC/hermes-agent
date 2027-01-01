"""An outdated chat owner under steady work gets its moment of rest, and no reply is cut or refused for it."""

import asyncio
import contextlib
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.serve.lifecycle import owner_rest
from tests.agent_runtime.one_owner import persona_turns, shared_owner

pytestmark = pytest.mark.timeout(60)  # a real gateway start


def _until(happened, seconds=20):
    end = time.monotonic() + seconds
    while not happened():
        assert time.monotonic() < end, "did not come about"
        time.sleep(0.02)


def test_steady_work_gives_an_outdated_owner_its_rest(persona_turns, monkeypatch):
    """Two chats of which one always runs. The reply under way ends as it would, the other waits for it and comes after;
    one that takes too long is not waited for."""
    from gateway import restart_when_idle

    authority, model, _persona = persona_turns
    monkeypatch.setattr(owner_rest, "FIRST_AFTER_S", 0.2)
    monkeypatch.setattr(owner_rest, "SHORTEST_S", 1.5)
    runner = authority.held["runner"]
    monkeypatch.setattr(runner, "_sessions_only", True, raising=False)
    first, second = (authority.turn("hello").session_id for _ in range(2))

    def begins(chat, text, **step):
        model.script = [{"text": f"answer to {text}", **step}]
        before = len(model.requests)
        said = threading.Thread(target=lambda: ends.append(authority.turn(text, session_id=chat).outcome))
        ends: list[str] = []
        said.start()
        return before, said, ends

    slow = threading.Event()
    before, one, one_ended = begins(first, "a long one", until=slow)
    _until(lambda: len(model.requests) > before)

    async def asks():  # as upstream does: anew within a moment, whenever its closer look finds a reply being handed over
        while True:
            with contextlib.suppress(TimeoutError):
                return await asyncio.wait_for(restart_when_idle.await_idle(runner), 0.05)

    def waits():
        return any(live.claim_gate.locked() for live in authority.held["authority"].sessions.values())

    resting = asyncio.run_coroutine_threadsafe(asks(), authority.loop)
    _until(waits)
    before, two, two_ended = begins(second, "another")
    time.sleep(0.4)
    assert len(model.requests) == before and not resting.done(), "the second waits, the first goes on"
    _until(lambda: two_ended == ["completed"])  # too long: the others go on
    assert not one_ended and not resting.done()

    _until(waits)
    before, three, three_ended = begins(second, "a third")
    slow.set()
    assert resting.result(10) is True
    one.join(5)
    assert one_ended == ["completed"] and len(model.requests) == before, "its moment of rest: nothing runs, nothing starts"
    _until(lambda: three_ended == ["completed"])  # here it did not leave: the message was kept and is answered
    for thread in (one, two, three):
        thread.join(5)


def test_a_gate_that_is_not_free_at_once_holds_up_nothing(monkeypatch):
    """One just opened for somebody who waits at it, and keeps it: the other chats' gates close without it."""
    from gateway import session_authorities

    async def closes():
        chats = {name: SimpleNamespace(claim_gate=asyncio.Lock()) for name in ("compressed", "other")}
        monkeypatch.setattr(session_authorities, "all_authorities", lambda _runner: [SimpleNamespace(sessions=chats)])
        gate, other = chats["compressed"].claim_gate, chats["other"].claim_gate
        await gate.acquire()
        compression = asyncio.create_task(gate.acquire())
        await asyncio.sleep(0)
        gate.release()
        assert not gate.locked()
        rest = owner_rest._Rest(-owner_rest.FIRST_AFTER_S)
        async with asyncio.timeout(1):
            await rest.goes_on(None, 0.0)
        assert compression.done() and rest.gates._held == [other]
        rest.gates.open()
        assert gate.locked() and not other.locked(), "it opens its own alone"

    asyncio.run(closes())
