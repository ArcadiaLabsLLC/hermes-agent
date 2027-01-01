"""An outdated chat owner under steady work gets its moment of rest, and no reply is cut or refused for it."""

import asyncio
import contextlib
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime import launcher_supervision
from agent_runtime.serve.lifecycle import files_replaced, owner_rest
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


def test_a_message_waits_for_the_restart_while_hermes_files_are_replaced(persona_turns, monkeypatch):
    """A reply that runs goes on; a page of the docs holds nobody; and with no restart the chats go on by themselves.
    Where no Eternia listens, as in a terminal's Hermes, nobody would restart it and no message waits."""
    authority, model, _persona = persona_turns
    chat, other = (authority.turn("hello").session_id for _ in range(2))
    on_disk, compared = {"commit": "1" * 40, "stale": False}, []
    monkeypatch.setattr(files_replaced, "checkout_revision_fingerprint", lambda _root: f"git:refs/heads/main:{on_disk['commit']}")
    monkeypatch.setattr(files_replaced, "running_build_status",
                        lambda: compared.append(on_disk["stale"]) or SimpleNamespace(stale=on_disk["stale"]))
    eternia = SimpleNamespace(has_subscribers=lambda: True)
    monkeypatch.setattr(files_replaced, "owner_in_this_process", lambda: authority)
    monkeypatch.setattr(files_replaced, "LIST_SUBSCRIPTIONS", eternia)
    assert authority.turn("only the docs moved", session_id=chat).outcome == "completed"

    on_disk.update(commit="3" * 40, stale=True)
    # MUTATION: hold whoever is there and each of these three waits out the two minutes.
    for where, name, nobody in ((files_replaced, "owner_in_this_process", lambda: None),
                                (launcher_supervision, "eternia_is_gone", lambda: True),
                                (files_replaced, "LIST_SUBSCRIPTIONS", SimpleNamespace(has_subscribers=lambda: False))):
        with monkeypatch.context() as alone:
            alone.setattr(where, name, nobody)
            assert authority.turn(f"nobody restarts it: {name}", session_id=chat).outcome == "completed"
    on_disk.update(commit="1" * 40, stale=False)
    compared.clear()

    slow, ends = threading.Event(), []

    def sends(session, text):
        said = threading.Thread(target=lambda: ends.append((text, authority.turn(text, session_id=session).outcome)))
        said.start()
        return said

    model.script = [{"text": "a long answer", "until": slow}]
    before = len(model.requests)
    one = sends(other, "long")
    _until(lambda: len(model.requests) > before)
    on_disk.update(commit="2" * 40, stale=True)
    before, two = len(model.requests), sends(chat, "waits")
    slow.set()
    # MUTATION: leave ``hold_new_turns`` out and nobody looks at the files: the message is asked at once.
    _until(lambda: ends == [("long", "completed")] and compared[-1:] == [True])
    time.sleep(0.4)
    assert len(model.requests) == before
    monkeypatch.setattr(files_replaced, "HOLDS_AT_MOST_S", 0.5)
    _until(lambda: ends[1:] == [("waits", "completed")])
    for thread in (one, two):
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
