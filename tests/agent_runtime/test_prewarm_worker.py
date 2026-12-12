"""The prewarm worker's door: a raising item never kills the one thread (promotion and
defer+resume are covered through ``persona_chat_actor_prewarm`` in
``test_prewarm_order_downstream.py``)."""

from __future__ import annotations

from agent_runtime.chat_turn.warmup.prewarm_worker import DONE, PrewarmWorker


def test_a_raising_item_is_dropped_and_the_next_one_still_runs():
    ran: list[str] = []

    def work(key, payload, _priority):
        ran.append(key)
        if key == "boom":
            raise RuntimeError("construction failed")
        return DONE

    worker = PrewarmWorker(work, name="test-prewarm-worker", autostart=True)
    try:
        assert worker.request("boom", payload="link") == "started"
        assert worker.join(5)
        assert worker.request("after") == "started"
        assert worker.join(5)
        assert ran == ["boom", "after"]
        assert worker.is_alive(), "the raise killed the worker thread"
        assert not worker.pending() and not worker.payloads()
    finally:
        assert worker.stop(timeout=2)
