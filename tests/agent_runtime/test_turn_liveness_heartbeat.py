"""A quiet provider wait remains observable until terminal settlement."""
import threading
import time
from types import SimpleNamespace
import pytest
from agent_runtime.chat_turn.engine.tool_heartbeat import ToolHeartbeat


def test_quiet_turn_heartbeat_runs_without_live_tools_and_stops():
    beat = threading.Event()
    frames = []
    def emit(frame):
        frames.append(frame)
        beat.set()
    emitter = SimpleNamespace(turn_id="quiet", elements=[], _started_at=time.monotonic(), _emit_chat_frame=emit)
    heartbeat = ToolHeartbeat(emitter, interval=0.01)
    heartbeat.ensure_running()
    assert beat.wait(2)
    heartbeat.stop()
    heartbeat._thread.join(2)
    assert not heartbeat._thread.is_alive()
    assert frames[0]["type"] == "turn.progress"
    assert frames[0]["turn_id"] == "quiet"
    assert frames[0]["elapsed_ms"] >= 0
    assert frames[0]["next_heartbeat_after_ms"] == 10


@pytest.mark.parametrize("blocked_type", ["turn.progress", "tool.progress"])
def test_inflight_heartbeat_cannot_emit_progress_after_real_finish(monkeypatch, blocked_type):
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    frames, errors = [], []
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", lambda frame: frames.append(frame))
    # Schedule the real beat ourselves so the race never depends on wall time.
    monkeypatch.setattr(ToolHeartbeat, "ensure_running", lambda self: None)
    emitter = chat_frame_emitter._ChatProtocolV2Emitter(turn_id="finish-race", client_message_id="finish-race")
    emitter.delta("reply")
    emitter.elements.append({"kind": "tool", "state": "started", "name": "terminal", "id": "tool", "seq": 2})
    real_emit = emitter._emit_chat_frame
    def blocked_emit(frame):
        if frame["type"] == blocked_type:
            entered.set()
            if not release.wait(2):
                raise AssertionError("test failed to release heartbeat")
        real_emit(frame)
    monkeypatch.setattr(emitter, "_emit_chat_frame", blocked_emit)
    def beat():
        try: emitter._heartbeat.beat()
        except Exception as exc: errors.append(exc)
    worker = threading.Thread(target=beat, daemon=True)
    worker.start()
    try:
        assert entered.wait(2)
        # The real finish stops the heartbeat; it must not wait for the blocked beat.
        emitter.finish(state="completed")
        assert emitter._heartbeat._stop.is_set()
        assert frames[-1]["type"] == "turn.end"
    finally:
        release.set()
        worker.join(2)
    assert not worker.is_alive() and not errors
    types = [frame["type"] for frame in frames]
    terminal = types.index("turn.end")
    assert "segment.end" in types[:terminal]
    assert types.count("turn.end") == 1
    assert not any(kind in {"turn.progress", "tool.progress"} for kind in types[terminal + 1:])


def test_an_emitter_dropped_without_finish_stops_its_heartbeat(monkeypatch):
    """The owner bounds the beat: no ``finish`` call, and still no beat after teardown."""
    import functools
    import gc
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    frames = []
    beat = threading.Event()
    def emit(frame):
        frames.append(frame)
        if frame["type"] == "turn.progress":
            beat.set()
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", emit)
    monkeypatch.setattr(chat_frame_emitter, "ToolHeartbeat", functools.partial(ToolHeartbeat, interval=0.02))
    emitter = chat_frame_emitter._ChatProtocolV2Emitter(turn_id="dropped", client_message_id="dropped")
    assert beat.wait(2), "the heartbeat never beat"
    thread = emitter._heartbeat._thread
    del emitter
    gc.collect()
    thread.join(2)
    assert not thread.is_alive(), "a dropped emitter's heartbeat outlived it"
    settled = len(frames)
    time.sleep(0.1)
    assert [f["type"] for f in frames[settled:]] == []
    assert not any(f["type"] == "turn.end" for f in frames)  # finish() was never called


def test_quiet_gap_beats_reach_the_serve_request_lane(monkeypatch):
    """RT-TURN-PROGRESS-BEATS-NOT-REACHING-LAUNCHER: a turn quiet between frames (a long
    reasoning wait) still puts ``turn.progress`` on the serve's per-request frame lane,
    tagged with the request id, from the heartbeat thread, until ``turn.end``."""
    import contextvars
    import functools
    import json
    import sys
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    from hermes_cli.harness_parts.serve.frames import _LineFrameProxy, _request_id

    class _Sink:
        def __init__(self):
            self.frames = []

        def emit(self, frame):
            self.frames.append(frame)

    sink = _Sink()
    monkeypatch.setattr(sys, "stdout", _LineFrameProxy(sink, "stdout"))
    monkeypatch.setattr(chat_frame_emitter, "ToolHeartbeat", functools.partial(ToolHeartbeat, interval=0.02))
    beats = threading.Event()

    def handler():  # the serve worker: request id bound, then the turn runs on it
        _request_id.set("req-quiet")
        emitter = chat_frame_emitter._ChatProtocolV2Emitter(turn_id="quiet-gap", client_message_id="quiet-gap")
        emitter.delta("thinking about it")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and sum(
            1 for f in sink.frames if '"turn.progress"' in f["line"]) < 3:
            time.sleep(0.01)
        beats.set()
        emitter.finish(state="completed")

    worker = threading.Thread(target=lambda: contextvars.Context().run(handler))
    worker.start()
    worker.join(10)
    assert beats.is_set()
    lines = [(f["id"], f["event"], json.loads(f["line"])) for f in sink.frames]
    assert {rid for rid, _, _ in lines} == {"req-quiet"}
    assert {event for _, event, _ in lines} == {"stdout"}
    progress = [frame for _, _, frame in lines if frame["type"] == "turn.progress"]
    assert len(progress) >= 3
    assert all(frame["turn_id"] == "quiet-gap" and frame["protocol_version"] == 2 for frame in progress)
    elapsed = [frame["elapsed_ms"] for frame in progress]
    assert elapsed == sorted(elapsed)
    seqs = [frame["frame_seq"] for _, _, frame in lines]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert lines[-1][2]["type"] == "turn.end"
