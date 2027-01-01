"""What sleeps in the serve wakes when something is written, here or in the chats' process, and not before."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.serve import OwnerHold
from agent_runtime.serve_process import liveness, owed_pass
from agent_runtime.store import RING_LOG, RING_OWED, ring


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
