"""While somebody waits for an answer, agents' turns stand back for a moment, and go on all the same."""

from __future__ import annotations

import asyncio
import importlib
import threading
import time
import types

import pytest

from agent_runtime.vocabulary import give_way, somebody_waits, stand_back

pytestmark = pytest.mark.timeout(20)


def _in_a_thread(work):
    said = []
    thread = threading.Thread(target=lambda: said.append(work()))
    thread.start()
    thread.join(10)
    return said[0]


def _stood(times=1):
    begun = time.monotonic()
    for _ in range(times):
        give_way()
    return time.monotonic() - begun


def test_a_turn_stands_back_while_somebody_waits_and_no_longer():
    assert _in_a_thread(_stood) < stand_back.AT_ONCE_S / 2
    with somebody_waits():
        assert _in_a_thread(_stood) >= stand_back.AT_ONCE_S * .9
    with somebody_waits():
        threading.Timer(.005, stand_back._open.less).start()  # answered
        assert _in_a_thread(_stood) < stand_back.AT_ONCE_S
        stand_back._open.more()
    assert stand_back._open.none.is_set()


def test_their_own_work_never_stands_back():
    with somebody_waits():
        assert _stood() < stand_back.AT_ONCE_S / 2
        assert asyncio.run(asyncio.to_thread(_stood)) < stand_back.AT_ONCE_S / 2  # a thread it asks


def test_the_loop_never_stands_back():
    async def on_it():
        return _stood()

    with somebody_waits():
        assert _in_a_thread(lambda: asyncio.run(on_it())) < stand_back.AT_ONCE_S / 2


def test_a_turn_goes_on_while_lists_are_always_asked():
    """However often it comes by: over time at most a quarter of its time, and what it had saved."""
    def turn():
        begun, stood = time.monotonic(), 0.0
        while time.monotonic() - begun < 1.5:
            once = _stood()
            stood += once if once > stand_back.AT_ONCE_S / 2 else 0.0
        return stood

    with somebody_waits():
        stood = _in_a_thread(turn)
    assert .2 < stood < 1.5 * stand_back.SHARE + stand_back._SAVED_AT_MOST_S + .1


def test_only_what_somebody_waits_for_is_waited_for():
    from agent_runtime.serve_process.request_pool import RequestPool

    pool, go = RequestPool(1), threading.Event()
    try:
        waits = lambda: not stand_back._open.none.is_set()
        ahead = pool.submit_read(go.wait, 5, origin="eternia/launch_read_ahead")
        work = pool.submit(go.wait, 5)
        assert not waits()
        read, answer = pool.submit_read(go.wait, 5), pool.submit_answer(go.wait, 5)
        assert waits()
        go.set()
        for job in (ahead, work, read, answer):
            job.result(5)
        for _ in range(100):  # a callback runs just after the result is there
            if not waits():
                break
            time.sleep(.01)
        assert not waits()
    finally:
        pool.shutdown()
    with pytest.raises(RuntimeError):
        pool.submit_read(go.wait)
    assert not waits()


def test_a_press_is_waited_for(monkeypatch):
    from agent_runtime.chat_binding import acting_account
    from gateway.session_controls import AuthorityConnection

    seen = []

    async def dispatch(self, request):
        seen.append((request["method"], stand_back._open.none.is_set()))
        return {}

    monkeypatch.setattr(AuthorityConnection, "dispatch", dispatch)
    monkeypatch.setattr(acting_account, "_leave_the_banner_out_for_eternia", lambda: None)
    acting_account.hold_connections_to_their_account(lambda *_: None)
    for method in ("approval.respond", "session.interrupt", "session.list"):
        asyncio.run(AuthorityConnection.dispatch(types.SimpleNamespace(), {"method": method, "params": {}}))
    assert seen == [("approval.respond", False), ("session.interrupt", False), ("session.list", True)]


def test_each_place_still_does_its_work():
    from agent_runtime.serve.lifecycle.turns_stand_back import _PLACES, turns_stand_back
    from agent_runtime.serve.lifecycle.turn_steps import name_a_turns_steps
    from tests.agent_runtime.wrapped_once import layers

    loaded = [importlib.import_module(module) for module, _ in _PLACES]
    for _profile in range(2):
        turns_stand_back()
        name_a_turns_steps()  # as in Hermes: at a place both change, one lies over the other
    for module, (_, name) in zip(loaded, _PLACES):
        # MUTATION: leave out ``_put_it_there``'s look at what is there and a second profile's registration puts on another.
        assert layers(module, name).count("standing_back") == 1, name
    from hermes_cli.plugins import PluginManager

    assert PluginManager()._invoke_hook_callback(lambda said, **_: said, {"said": "here"}) == "here"


def test_a_message_goes_before_what_is_only_shown(monkeypatch):
    """The other way round: a page's list of models begins once the message's model is asked, or after its time."""
    done = []

    def page():
        with stand_back.only_shown("a page"):
            done.append(True)

    def begun():
        (thread := threading.Thread(target=page, daemon=True)).start()
        return thread

    page()  # at once: no message
    stand_back.message_sent("chat")
    stand_back.message_first()  # what is not only shown never waits
    thread = begun()
    stand_back.message_reached_its_model("another")
    thread.join(.05)
    assert len(done) == 1
    stand_back.message_reached_its_model("chat")
    thread.join(5)
    assert len(done) == 2
    # One that never gets there is not waited for for ever.
    monkeypatch.setattr(stand_back, "MESSAGE_FIRST_S", .05)
    stand_back.message_sent("stopped")
    begun().join(5)
    assert len(done) == 3


def test_what_is_only_shown_comes_at_last_however_many_are_sent(monkeypatch):
    monkeypatch.setattr(stand_back, "MESSAGES_FIRST_S", .1)
    monkeypatch.setattr(stand_back._messages, "until", {})
    came = threading.Event()

    def page():
        with stand_back.only_shown("a page"):
            for _ in range(20):  # a list's providers: its time is for all of them
                stand_back.message_first()
            came.set()

    stand_back.message_sent("0")
    threading.Thread(target=page, daemon=True).start()
    for chat in range(1, 100):
        stand_back.message_sent(str(chat))
        if came.wait(.01):
            break
    assert came.is_set()


def test_a_message_sent_during_a_list_of_models_goes_first():
    from agent_runtime.providers.pool_snapshot import credential_pool_snapshot, snapshot_get

    asked, sent, went_on = threading.Event(), threading.Event(), threading.Event()

    def models():
        with stand_back.only_shown("a page"), credential_pool_snapshot():
            snapshot_get("one")
            asked.set()
            sent.wait(5)
            snapshot_get("the next")
            went_on.set()

    threading.Thread(target=models, daemon=True).start()
    assert asked.wait(5)
    stand_back.message_sent("chat")
    sent.set()
    assert not went_on.wait(.05)
    stand_back.message_reached_its_model("chat")
    assert went_on.wait(5)


@pytest.mark.parametrize("answer, left", [({"result": {}}, True), ({"error": {}}, False)])
def test_a_sent_message_is_known_until_it_is_refused(monkeypatch, answer, left):
    from agent_runtime.chat_binding import acting_account
    from gateway.session_controls import AuthorityConnection

    async def dispatch(self, request):
        assert "chat" in stand_back._messages.until
        return answer

    monkeypatch.setattr(stand_back._messages, "until", {})
    monkeypatch.setattr(AuthorityConnection, "dispatch", dispatch)
    monkeypatch.setattr(acting_account, "_leave_the_banner_out_for_eternia", lambda: None)
    acting_account.hold_connections_to_their_account(lambda *_: None)
    asyncio.run(AuthorityConnection.dispatch(types.SimpleNamespace(), {"method": "prompt.submit", "params": {"session_id": "chat"}}))
    assert ("chat" in stand_back._messages.until) is left
