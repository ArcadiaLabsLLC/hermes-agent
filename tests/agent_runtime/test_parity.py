from agent_runtime.store import events_watermark
from agent_runtime.vocabulary import ProjectionAccountant


def test_a_by_design_flood_cannot_starve_the_one_anomalous_drop():
    """H3 (plan ``realm-pull-live-projection``). THE live shape, in miniature.

    On the operator's store 132 by-design ``instance_retired`` rows filled every
    one of the 50 FIFO slots before the single ``session_not_in_db`` row was
    recorded, so the launcher's amber "projection drops 1" chip shipped with
    ``hasDetail == false`` — a bare pill with nothing behind it, and naming the
    offender took a Python join over a saved snapshot.

    The by-design half is bounded FIRST, and the anomalous rows lead the sample.

    Kill-mutation: put both kinds back in one FIFO list.
    """

    acct = ProjectionAccountant("persona_chat_history")
    for index in range(60):
        acct.drop("instance_retired", entity_id=f"retired_{index}", by_design=True)
    acct.drop("session_not_in_db", entity_id="personainst_profile_alice")

    samples = acct.drop_samples()
    assert samples[0]["code"] == "session_not_in_db"
    assert samples[0]["entity_id"] == "personainst_profile_alice"
    assert len(samples) <= 50
    # The envelope's own numbers do not move: every drop is still tallied and
    # the by-design declaration still rides the summary.
    assert acct.summary()["reasons"] == {"instance_retired": 60, "session_not_in_db": 1}
    assert acct.summary()["dropped"] == 61
    assert acct.summary()["by_design"] == ["instance_retired"]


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
