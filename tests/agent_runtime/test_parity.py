from agent_runtime.store import events_watermark
from agent_runtime.vocabulary import ProjectionAccountant


def test_projection_accountant_tallies_and_samples():
    acct = ProjectionAccountant("demo")
    acct.consider(10)
    acct.include(7)
    acct.drop("redacted", entity_id="msg_1")
    acct.drop("tail_truncated", count=2, entity_id="inst_1")
    acct.mark_truncated()

    summary = acct.summary()
    assert summary["considered"] == 10
    assert summary["included"] == 7
    assert summary["dropped"] == 3  # 1 redacted + 2 tail_truncated
    assert summary["reasons"] == {"redacted": 1, "tail_truncated": 2}
    assert summary["truncated"] is True

    samples = acct.drop_samples()
    # count>1 still records ONE sample record (the tally carries the count).
    assert [s["code"] for s in samples] == ["redacted", "tail_truncated"]
    assert samples[0]["entity_id"] == "msg_1"


def test_projection_accountant_declares_by_design_reason_codes():
    """A bounded lane and a broken join both "drop" — only one is a defect.

    The classification is declared at the emission site and rides the envelope
    so a reader never has to maintain its own reason allowlist (the Launcher's
    hardcoded copy went stale twice: flow_item_cap, then the persona-chat limit,
    each pinning the "projection drops" pill amber on a healthy runtime).
    """

    acct = ProjectionAccountant("persona_chat_history")
    acct.consider(163)
    acct.include(50)
    acct.drop("limit", count=103, by_design=True)
    acct.drop("session_not_in_db", count=10, entity_id="persona_chat_ghost")

    summary = acct.summary()
    # Existing keys are untouched: `dropped` still counts EVERY drop.
    assert summary["considered"] == 163
    assert summary["included"] == 50
    assert summary["dropped"] == 113
    assert summary["reasons"] == {"limit": 103, "session_not_in_db": 10}
    # Additive key: only the deliberate bound is declared by-design.
    assert summary["by_design"] == ["limit"]
    # A reader subtracts by-design reasons itself and is left with the anomaly.
    # There is deliberately no ``dropped_by_design`` accessor to do it for
    # them: it was a second authority for a number ``summary()`` already
    # carries, and only tests ever asked it.
    assert sum(summary["reasons"][code] for code in summary["by_design"]) == 103
    anomalous = summary["dropped"] - sum(
        summary["reasons"][code] for code in summary["by_design"]
    )
    assert anomalous == 10


def test_projection_accountant_summary_shape_is_stable_without_by_design_drops():
    acct = ProjectionAccountant("demo")
    acct.consider(3)
    acct.include(2)
    acct.drop("no_instance_match", entity_id="s1")

    summary = acct.summary()
    # The key is ALWAYS present; empty list = every drop here is anomalous.
    assert summary["by_design"] == []
    assert set(summary) == {
        "considered",
        "included",
        "dropped",
        "reasons",
        "truncated",
        "by_design",
    }
    assert ProjectionAccountant("empty").summary()["by_design"] == []


def test_projection_accountant_by_design_declaration_is_per_code_and_sticky():
    acct = ProjectionAccountant("demo")
    acct.drop("tail_truncated", by_design=True)
    acct.drop("tail_truncated")  # same code, undeclared at this site
    assert acct.summary()["by_design"] == ["tail_truncated"]
    assert acct.summary()["reasons"] == {"tail_truncated": 2}


def test_drop_samples_carry_the_by_design_flag():
    acct = ProjectionAccountant("demo")
    acct.drop("flow_item_cap", count=4, entity_id="task_1", by_design=True)
    acct.drop("unrenderable_entry", entity_id="inst_1")

    by_code = {sample["code"]: sample for sample in acct.drop_samples()}
    assert by_code["flow_item_cap"]["by_design"] is True
    assert by_code["unrenderable_entry"]["by_design"] is False


def test_projection_accountant_caps_drop_samples():
    acct = ProjectionAccountant("demo")
    for index in range(120):
        acct.drop("noisy", entity_id=f"e{index}")
    assert acct.summary()["reasons"]["noisy"] == 120  # full tally
    assert len(acct.drop_samples()) == 50  # bounded sample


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


def test_an_all_anomalous_projection_still_gets_the_whole_budget():
    """ANTI-VACUITY for the split: reserving a floor for anomalous rows must not
    have shrunk what an anomalous-only projection can sample. The by-design cap
    is a ceiling on ONE half, not a new total."""

    acct = ProjectionAccountant("demo")
    for index in range(120):
        acct.drop("unrenderable_entry", entity_id=f"e{index}")
    assert len(acct.drop_samples()) == 50
    assert all(sample["by_design"] is False for sample in acct.drop_samples())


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


# B5 (2026-07-31): ``test_parity_warnings_flags_open_incident_budget`` stood
# here, hand-feeding ``summary: {"open_tasks": 0, "open_incidents": 101}`` — a
# summary shape ``build_snapshot`` has not emitted since contract 45 reduced the
# block to ``persona_instances``. This test WAS the only thing in the repo that
# ever produced ``open_incidents``, so it kept an unreachable production branch
# looking covered and green: a closed loop, not coverage (the same rule that
# retired the test-only modules in ledger item 2). The branch, the
# ``open_incident_warning_threshold`` knob it read, and this test went together.
# Reachability of every remaining warning code is now gated executably by
# tests/agent_runtime/test_parity_warning_catalog.py.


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


def test_readable_log_carries_no_error_key(isolate_agent_runtime_root):
    from hermes_time import now

    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    log = EventLog()
    log.append(Event(ts=now(), type="persona_instance.created", task_id="t1", run_id=None, persona_id=None))

    wm = events_watermark()

    assert wm["event_offset"] > 0
    assert "event_offset_error" not in wm


