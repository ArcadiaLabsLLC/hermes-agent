from agent_runtime.store import events_watermark


def test_events_watermark_reports_offset(isolate_agent_runtime_root):
    from hermes_time import now

    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    log = EventLog()
    log.append(Event(ts=now(), type="persona_instance.created", task_id="t1", run_id=None, persona_id=None))

    wm = events_watermark(last_event_ts="2026-06-25T00:00:00Z")
    assert wm["event_offset"] > 0  # file has bytes
    assert wm["last_event_ts"] == "2026-06-25T00:00:00Z"
    assert wm["captured_at"] is not None


# ── an unreadable log has no position, and 0 is a position ──────────────────
#
# ``except OSError: offset = 0`` made an unreadable event log indistinguishable
# from an empty one. Every downstream reader acts on 0 as a real cursor at the
# head of the log.


def test_events_watermark_reports_unknown_when_the_log_cannot_be_read(monkeypatch):
    import agent_runtime.store.event_watermark as parity_mod

    def _boom():
        raise OSError(32, "The process cannot access the file")

    monkeypatch.setattr(parity_mod.event_rotation, "log_end_offset", _boom)

    wm = events_watermark(last_event_ts="2026-08-09T00:00:00Z")

    # NOT 0 — 0 is "the head of the log", which is a full replay, not an unknown.
    assert wm["event_offset"] is None
    assert "cannot access the file" in wm["event_offset_error"]
    # The rest of the marker still resolves; only the position is unknown.
    assert wm["last_event_ts"] == "2026-08-09T00:00:00Z"
    assert wm["captured_at"] is not None
