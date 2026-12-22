"""Native handler-entry anchor: one source, public frames/status, exact identities."""

import pytest

from agent_runtime.chat_turn import TurnPhaseMarks, safe_handler_anchor, safe_turn_phases, turn_timing_block

ANCHOR = "2026-10-07T12:00:00.123456Z"
OTHER = "2026-10-07T12:03:00.654321+00:00"


@pytest.mark.parametrize("invalid", [None, True, 4, {}, [], "", "s", "2026-10-07", "2026-10-07T12:00:00", "2026-99-07T12:00:00Z", "x" * 81])
def test_one_sanitizer_drops_invalid_anchor_on_all_projections(invalid):
    assert safe_handler_anchor(invalid) is None
    assert "anchored_at" not in (safe_turn_phases({"anchored_at": invalid}) or {})
    assert "anchored_at" not in (turn_timing_block(phases={"anchored_at": invalid}, profile_timing={}) or {})


@pytest.mark.parametrize("valid", [ANCHOR, OTHER])
def test_valid_handler_stamp_is_copied_without_clock_conversion(valid):
    assert safe_handler_anchor(valid) == valid
    assert turn_timing_block(phases={"anchored_at": valid}, profile_timing={}) == {"anchored_at": valid}


def test_start_uses_supplied_handler_anchor_not_emitter_clock(monkeypatch):
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    frames = []
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", lambda payload: frames.append(payload))
    marks = TurnPhaseMarks(monotonic=lambda: 10.0, wall_now=lambda: ANCHOR)
    emitter = chat_frame_emitter.ChatProtocolV2Emitter(turn_id="delayed", client_message_id="delayed", clock=lambda: 999.0, turn_phases=marks)
    try:
        start = frames[0]
        assert start["type"] == "turn.start"
        assert start["anchored_at"] == marks.anchored_at == ANCHOR
        assert start["turn_id"] == start["client_message_id"] == "delayed"
    finally:
        emitter.finish(state="complete")


@pytest.mark.parametrize("anchor", ["not a stamp", "2026-10-07T12:00:00", None])
def test_start_omits_invalid_or_absent_handler_stamp(monkeypatch, anchor):
    from types import SimpleNamespace
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    frames = []
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", frames.append)
    emitter = chat_frame_emitter.ChatProtocolV2Emitter(turn_id="invalid", client_message_id="invalid", turn_phases=SimpleNamespace(anchored_at=anchor))
    try:
        assert "anchored_at" not in frames[0]
    finally:
        emitter.finish(state="complete")


def test_legacy_emitter_does_not_invent_anchor(monkeypatch):
    from agent_runtime.chat_turn.engine import chat_frame_emitter
    frames = []
    monkeypatch.setattr(chat_frame_emitter, "_emit_chat_frame", lambda payload: frames.append(payload))
    emitter = chat_frame_emitter.ChatProtocolV2Emitter(turn_id="old", client_message_id=None, clock=lambda: 999.0)
    try:
        assert "anchored_at" not in frames[0]
    finally:
        emitter.finish(state="complete")
