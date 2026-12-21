"""A live tool's progress beat stops at terminal settlement and with its emitter."""
import threading
import time
from agent_runtime.chat_turn.engine.tool_heartbeat import ToolHeartbeat


def test_inflight_heartbeat_cannot_emit_progress_after_real_finish(monkeypatch):
    blocked_type = "tool.progress"
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    frames, errors = [], []
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", lambda frame: frames.append(frame))
    # Schedule the real beat ourselves so the race never depends on wall time.
    monkeypatch.setattr(ToolHeartbeat, "ensure_running", lambda self: None)
    emitter = chat_frame_emitter.ChatProtocolV2Emitter(turn_id="finish-race", client_message_id="finish-race")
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
    assert "tool.progress" not in types[terminal + 1:]


def test_an_emitter_dropped_without_finish_stops_its_heartbeat(monkeypatch):
    """The owner bounds the beat: no ``finish`` call, and still no beat after teardown."""
    import functools
    import gc
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    frames = []
    beat = threading.Event()
    def emit(frame):
        frames.append(frame)
        if frame["type"] == "tool.progress":
            beat.set()
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", emit)
    monkeypatch.setattr(chat_frame_emitter, "ToolHeartbeat", functools.partial(ToolHeartbeat, interval=0.02))
    emitter = chat_frame_emitter.ChatProtocolV2Emitter(turn_id="dropped", client_message_id="dropped")
    emitter.elements.append({"kind": "tool", "state": "started", "name": "terminal", "id": "tool", "seq": 1})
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
