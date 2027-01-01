"""What sleeps in the serve wakes when something is written, here or in the chats' process, and not before."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.serve import OwnerHold
from agent_runtime.serve.lifecycle import owner_news
from agent_runtime.serve.lifecycle.loaded_report import say_what_is_loaded
from agent_runtime.serve_process import liveness, owed_pass
from agent_runtime.store import RING_LOG, RING_OWED, ring, rings_heard


def _until(true, seconds=5):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.01)
    return true()


@pytest.fixture
def stop():
    stop = threading.Event()
    yield stop
    stop.set()
    ring(RING_LOG)


@pytest.mark.skipif(os.name == "nt", reason="the pipe is asked the same question by upstream's own client")
def test_what_the_chats_process_writes_rings_in_the_serve_and_its_end_is_known_at_once(tmp_path, monkeypatch, stop):
    from gateway.control_socket import GatewayControlServer

    for name in ("__init__", "stop"):
        monkeypatch.setattr(GatewayControlServer, name, getattr(GatewayControlServer, name))
    monkeypatch.setattr("hermes_constants.get_default_hermes_root", lambda home=None: tmp_path)
    say_what_is_loaded()
    heard = []
    monkeypatch.setattr(owner_news, "ring", heard.append)  # both programs are this one here
    monkeypatch.setattr(owner_news, "_said_here", lambda said: False)

    async def owner_lives():
        server = GatewayControlServer(tmp_path)
        assert await server.start()
        threading.Thread(target=owner_news.hear_the_owner, args=(stop, tmp_path), daemon=True).start()
        assert await asyncio.to_thread(_until, lambda: len(heard) == 3)  # it came: what it wrote before is not known
        await asyncio.sleep(0.2)
        assert len(heard) == 3
        ring(RING_OWED)
        assert await asyncio.to_thread(_until, lambda: heard[3:] == [RING_OWED])
        await asyncio.sleep(0.1)
        monkeypatch.setattr(owner_news, "ring", lambda what: ring(what) if what == "ending" else heard.append(what))
        began = time.monotonic()
        await server.stop()
        return began

    # The end of the process waits for the thread an open question holds: ``asyncio.run`` does too.
    began = asyncio.run(owner_lives())
    assert time.monotonic() - began < 5 and _until(lambda: len(heard) == 7)


def test_an_owner_in_the_serve_itself_is_not_rung_after(tmp_path, monkeypatch, stop):
    asked = []

    def owner(_root, _verb, *, params, timeout):
        asked.append(params)
        if params:
            stop.wait(0.05)
        return rings_heard(), True

    monkeypatch.setattr("gateway.control_socket.query_gateway_control_checked", owner)
    before = rings_heard()
    threading.Thread(target=owner_news.hear_the_owner, args=(stop, tmp_path), daemon=True).start()
    assert _until(lambda: len(asked) >= 3)
    assert rings_heard() == before


def test_the_resting_pump_wakes_for_a_request_and_for_the_log(monkeypatch, stop):
    asked = []
    monkeypatch.setattr(liveness, "read_owner_hold", lambda last: asked.append(1) or OwnerHold())
    serve = SimpleNamespace(liveness_stop=stop, liveness_pump_interval_seconds=0.01, pump_bell=threading.Event(),
                            inflight={}, inflight_lock=threading.Lock(), owner_hold=OwnerHold())
    threading.Thread(target=liveness.LivenessPump._liveness_pump, args=(serve,), daemon=True).start()
    assert _until(lambda: len(asked) == 2)
    for wakes, looks in ((serve.pump_bell.set, 4), (lambda: ring(RING_LOG), 6)):
        time.sleep(0.2)
        assert len(asked) == looks - 2
        wakes()
        assert _until(lambda: len(asked) == looks)


def test_an_owed_answer_is_looked_at_each_second_and_nothing_owed_is_not(monkeypatch, stop, tmp_path):
    passes, owed = [], []
    monkeypatch.setattr(owed_pass, "_pass", lambda _background: passes.append(1))
    monkeypatch.setattr(owed_pass, "_owed", lambda: bool(owed))
    monkeypatch.setattr(owed_pass, "_TICK_SECONDS", 0.02)
    owed_pass.start_owed_pass(stop_event=stop, home=tmp_path)
    assert _until(lambda: passes)
    time.sleep(0.2)
    assert len(passes) == 1
    owed.append("a note")
    ring(RING_OWED)
    assert _until(lambda: len(passes) > 5)


def test_lens_without_a_monitor_sleeps_until_its_store_is_written(stop):
    from agent_runtime.lens.poller import lens_writes, wait_for_work

    written, began = lens_writes(), time.monotonic()
    threading.Timer(0.1, ring, (RING_LOG,)).start()
    wait_for_work(stop, written, True)
    assert 0.05 < time.monotonic() - began < 5 and written.is_set()
