"""Settle push (h-settle-push, 2026-10-10): every chat-turn settle reaches the launcher.

Contract: ``docs/agent-runtime-harness/archive/settle-push-2026-10-10.md``. The
owner ruling is that hermes pushes and verifies the push landed; the launcher
never polls. So each test here is about the PUSH side: the settle rides a channel
the stream producer cannot take down, it is re-sent until acked, an unacked one
ends in a typed undelivered record, and an ack (once or twice) retires it.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from datetime import timedelta

import pytest

from agent_runtime import chat_turn_settles as settles
from agent_runtime.chat_turn_settles import (
    STATE_ACKED,
    STATE_PENDING,
    STATE_UNDELIVERED,
    TurnOutcome,
    ack_settle,
    due_settles,
    note_push,
    read_settle,
    record_settle,
    settle_id_for,
)
from hermes_time import now
from tests.agent_runtime.test_serve_socket_lane import (
    WAIT,
    _read_until,
    client,
    running_serve,
)
from tests.agent_runtime.test_serve_stream_lane_parity import _stdio_serve

CMID = "cm-settle-1"
SESSION = "sess-settle-1"
TURN_ARGV = [
    "harness", "mission-chat", "message", "--session-id", SESSION,
    "--client-message-id", CMID, "--json", "hi",
]
REFUSAL = {
    "ok": False,
    "error_kind": "chat_provider_failed",
    "error": "the provider refused the turn",
    "next_expected": "check the provider key, then resend",
    "session_id": SESSION,
    "turn_id": "turn-77",
    "persona_instance_id": "personainst_exact_sibling",
    "persona_id": "shared-persona",
}


class _DeclaredProducerFailure(RuntimeError):
    code = "stream_store_unreadable"
    fix_hint = "repair the event log named in the service log"


def _raising_stream():
    def _factory():
        def _generate():
            yield {"type": "hydrate", "index": 0}
            raise _DeclaredProducerFailure("boom")

        return _generate()

    return _factory


def _refusing_turn(argv):
    sys.stdout.write(json.dumps(REFUSAL) + "\n")
    return 1


def _wait(predicate, timeout=WAIT):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("condition not met in time")


def _settled_frames(sink):
    return [frame for frame in sink.frames() if frame.get("event") == "turn_settled"]


# ── the push survives a raising stream producer ─────────────────────────────


def test_a_settle_reaches_a_socket_client_while_the_stream_producer_is_raising():
    with running_serve(dispatch=_refusing_turn, stream_source_factory=_raising_stream()) as handle:
        with client(handle, name="launcher") as (connection, _hello):
            connection.send({"op": "subscribe", "lane": "stream"})
            dropped = _read_until(connection, "subscription_dropped")
            # The drop frame carries what the producer's exception declared.
            assert dropped["reason"] == "producer_error:_DeclaredProducerFailure"
            assert dropped["refusal_class"] == "stream_store_unreadable"
            assert dropped["fix_hint"] == "repair the event log named in the service log"

            connection.send({"id": "turn-1", "argv": TURN_ARGV})
            exit_frame = _read_until(connection, "exit")
            assert exit_frame["code"] == 1
            # Durable BEFORE the exit frame.
            record = read_settle(settle_id_for(SESSION, CMID))
            assert record.persona_instance_id == "personainst_exact_sibling"
            assert record.persona_id == "shared-persona"
            assert record.frame()["persona_instance_id"] == "personainst_exact_sibling"
            assert record is not None and record.exit_code == 1

            settled = _read_until(connection, "turn_settled")
            assert settled["client_message_id"] == CMID
            assert settled["session_id"] == SESSION
            assert settled["turn_id"] == "turn-77"
            assert settled["exit_code"] == 1
            assert settled["refusal_class"] == "chat_provider_failed"
            assert settled["fix_hint"] == "check the provider key, then resend"
            assert settled["summary"] == "the provider refused the turn"
            assert settled["settle_id"] == settle_id_for(SESSION, CMID)

            connection.send({"op": "settle_ack", "settle_id": settled["settle_id"]})
            acked = _read_until(connection, "settle_acked")
            assert acked["retired"] is True
            assert read_settle(settled["settle_id"]).state == STATE_ACKED


def test_a_bare_producer_failure_keeps_the_historical_drop_shape():
    """Positive control for the drop keys: an exception that declares nothing adds nothing."""

    def _bare():
        def _generate():
            yield {"type": "hydrate", "index": 0}
            raise RuntimeError("boom")

        return _generate()

    with running_serve(stream_source_factory=lambda: _bare()) as handle:
        with client(handle, name="launcher") as (connection, _hello):
            connection.send({"op": "subscribe", "lane": "stream"})
            dropped = _read_until(connection, "subscription_dropped")
            assert dropped["reason"] == "producer_error:RuntimeError"
            assert "refusal_class" not in dropped and "fix_hint" not in dropped


# ── re-send, undelivered, ack, duplicate ack (through the serve) ────────────


def test_no_ack_is_re_sent_then_lands_in_the_undelivered_record(monkeypatch):
    monkeypatch.setattr(settles, "BACKOFF_BASE_SECONDS", 0.05)
    monkeypatch.setattr(settles, "MAX_ATTEMPTS", 3)
    monkeypatch.setattr(
        "hermes_cli.harness_parts.serve.settle_push.SETTLE_PUSH_TICK_SECONDS", 0.02
    )
    with _stdio_serve(dispatch=_refusing_turn) as (pipe, sink):
        pipe.send({"id": "turn-1", "argv": TURN_ARGV})
        record = _wait(
            lambda: (r := read_settle(settle_id_for(SESSION, CMID)))
            and r.state == STATE_UNDELIVERED and r
        )
        frames = _settled_frames(sink)
        assert [frame["attempt"] for frame in frames] == [1, 2, 3]
        assert record.attempts == 3
        assert record.undelivered_reason == settles.UNDELIVERED_RETRY_BUDGET
        _wait(lambda: "serve_settle_undelivered" in sink.text())
        time.sleep(0.2)
        assert len(_settled_frames(sink)) == 3  # nothing after the budget


def test_an_ack_retires_the_settle_and_a_duplicate_ack_is_harmless(monkeypatch):
    monkeypatch.setattr(settles, "BACKOFF_BASE_SECONDS", 0.05)
    monkeypatch.setattr(
        "hermes_cli.harness_parts.serve.settle_push.SETTLE_PUSH_TICK_SECONDS", 0.02
    )
    with _stdio_serve(dispatch=_refusing_turn) as (pipe, sink):
        pipe.send({"id": "turn-1", "argv": TURN_ARGV})
        first = _wait(lambda: _settled_frames(sink))[0]
        pipe.send({"op": "settle_ack", "id": "a1", "client_message_id": CMID, "session_id": SESSION})
        _wait(lambda: [f for f in sink.frames() if f.get("event") == "settle_acked" and f.get("id") == "a1"])
        pipe.send({"op": "settle_ack", "id": "a2", "settle_id": first["settle_id"]})
        acks = _wait(lambda: (rows := [f for f in sink.frames() if f.get("event") == "settle_acked"])
                     and len(rows) == 2 and rows)
        assert [ack["retired"] for ack in acks] == [True, False]
        record = read_settle(first["settle_id"])
        assert record.state == STATE_ACKED
        # A re-send can legitimately land before the first ack is read (the
        # backoff is 50 ms here), so count what was pushed BY the ack, then
        # prove nothing follows it across several backoff windows.
        pushed_before_ack = len(_settled_frames(sink))
        time.sleep(0.4)
        assert len(_settled_frames(sink)) == pushed_before_ack


def test_a_pending_settle_left_by_a_previous_serve_is_pushed_on_boot():
    record = record_settle(
        client_message_id=CMID, session_id=SESSION, request_id="old-rid",
        exit_code=1, outcome=TurnOutcome(refusal_class="chat_provider_failed"),
    )
    with _stdio_serve() as (_pipe, sink):
        frame = _wait(lambda: _settled_frames(sink))[0]
    assert frame["settle_id"] == record.settle_id
    assert frame["request_id"] == "old-rid"


def test_a_duplicate_refused_by_the_turn_claim_records_no_settle():
    gate = threading.Event()

    def _slow_turn(argv):
        gate.wait(WAIT)
        sys.stdout.write(json.dumps({"ok": True, "session_id": SESSION}) + "\n")
        return 0

    with _stdio_serve(dispatch=_slow_turn) as (pipe, sink):
        pipe.send({"id": "turn-1", "argv": TURN_ARGV})
        time.sleep(0.3)  # turn-1 holds the claim (the pool runs turns concurrently)
        pipe.send({"id": "turn-2", "argv": TURN_ARGV})
        _wait(lambda: [f for f in sink.frames() if f.get("id") == "turn-2" and f.get("event") == "exit"])
        assert read_settle(settle_id_for(SESSION, CMID)) is None
        gate.set()
        frame = _wait(lambda: _settled_frames(sink))[0]
    assert frame["request_id"] == "turn-1" and frame["exit_code"] == 0


# ── the outbox's own transitions ────────────────────────────────────────────


def _pending():
    return record_settle(
        client_message_id=CMID, session_id=SESSION, request_id="r1",
        exit_code=1, outcome=TurnOutcome(),
    )


def test_backoff_doubles_and_only_a_taken_frame_is_an_attempt():
    record = _pending()
    start = now()
    after_one = note_push(record.settle_id, delivered_to=1, at=start)
    assert after_one.attempts == 1 and after_one.state == STATE_PENDING
    assert due_settles(start + timedelta(seconds=1)) == []
    assert [r.settle_id for r in due_settles(start + timedelta(seconds=2.1))] == [record.settle_id]
    after_two = note_push(record.settle_id, delivered_to=1, at=start + timedelta(seconds=3))
    assert due_settles(start + timedelta(seconds=6)) == []
    assert due_settles(start + timedelta(seconds=7.1))
    nobody = note_push(record.settle_id, delivered_to=0, at=start + timedelta(seconds=8))
    assert nobody.attempts == after_two.attempts == 2


def test_no_listener_for_an_hour_is_undelivered_with_its_reason():
    record = _pending()
    later = now() + timedelta(seconds=settles.NO_LISTENER_SECONDS + 1)
    updated = note_push(record.settle_id, delivered_to=0, at=later)
    assert updated.state == STATE_UNDELIVERED
    assert updated.undelivered_reason == settles.UNDELIVERED_NO_LISTENER


def test_record_is_idempotent_on_session_and_client_message_id():
    first = _pending()
    again = record_settle(
        client_message_id=CMID, session_id=SESSION, request_id="r2",
        exit_code=0, outcome=TurnOutcome(),
    )
    assert again == first
    assert ack_settle(first.settle_id) is True
    assert ack_settle(first.settle_id) is False
    assert ack_settle("no-such-settle") is False


@pytest.mark.parametrize("refusal", sorted(settles.NON_TERMINAL_REFUSALS))
def test_a_duplicate_in_flight_answer_is_not_a_settle(refusal):
    assert record_settle(
        client_message_id=CMID, session_id=SESSION, request_id="r1",
        exit_code=2, outcome=TurnOutcome(refusal_class=refusal),
    ) is None


# ── the settle record is a new durable surface: no secret reaches it ────────

_LEAKED_KEY = "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcd"


@pytest.mark.parametrize(
    "line",
    [
        {"ok": False, "error_kind": "chat_provider_failed",
         "error": f"invalid key {_LEAKED_KEY}",
         "next_expected": f"replace {_LEAKED_KEY} in .env"},
        {"kind": "error", "error": {"code": "provider_auth", "message": f"key {_LEAKED_KEY} rejected",
                                     "hint": f"rotate {_LEAKED_KEY}"}},
    ],
)
def test_summary_and_fix_hint_are_redacted_before_they_are_recorded(line):
    outcome = settles.outcome_from_result_lines([json.dumps(line)])
    # Positive control: the line DID carry text into both fields.
    assert outcome.summary and outcome.fix_hint
    assert _LEAKED_KEY not in outcome.summary
    assert _LEAKED_KEY not in outcome.fix_hint


def _pusher(*, boot_id: str, non_owner: bool):
    """A SettlePush half over the real store, its delivery captured."""
    from contextlib import nullcontext
    from types import SimpleNamespace

    from hermes_cli.harness_parts.serve.settle_push import SettlePush

    pushed: list[str] = []
    fake = SimpleNamespace(
        boot_id=boot_id,
        _settle_store_scope=lambda: nullcontext(),
        _deliver_settle_frame=lambda frame: pushed.append(frame["request_id"]) or 1,
        _service_log=lambda _event: None,
        _another_serve_owns_this_root=lambda: non_owner,
    )
    return (lambda: SettlePush._push_due_settles(fake)), pushed


def _two_writers():
    for cmid, rid, writer in (("cm-own", "rid-own", "boot-child"), ("cm-other", "rid-other", "boot-owner")):
        record_settle(
            client_message_id=cmid, session_id=SESSION, request_id=rid, exit_code=1,
            outcome=TurnOutcome(refusal_class="chat_provider_failed"), recorded_by=writer,
        )


def test_a_non_owner_serve_pushes_only_the_settles_it_wrote():
    """Owner ruling 2026-10-10 (L5.10): one writer. A stdio child beside the socket
    owner no longer pushes — and counts an attempt for — the owner's records."""

    _two_writers()
    push, pushed = _pusher(boot_id="boot-child", non_owner=True)
    push()
    assert pushed == ["rid-own"]
    assert read_settle(settle_id_for(SESSION, "cm-other")).attempts == 0


def test_the_socket_owner_pushes_every_due_settle():
    """Positive control: the same two records, the owner's pass takes both."""

    _two_writers()
    push, pushed = _pusher(boot_id="boot-owner", non_owner=False)
    push()
    assert sorted(pushed) == ["rid-other", "rid-own"]


def test_a_host_that_does_not_answer_the_owner_question_fails_loudly():
    """L5.10: a SettlePush host with no owner answer must not fall back to pushing every record."""
    from hermes_cli.harness_parts.serve.settle_push import SettlePush

    class _Host(SettlePush):
        boot_id = "boot-x"

    with pytest.raises(NotImplementedError, match="_another_serve_owns_this_root"):
        _Host()._push_due_settles()


# ── RT-SETTLE-CLI-SEND-NO-SESSION: a plain-text send's settle names its turn and minted root ──


def _plain_new_session_turn(argv):
    """The real emit seam, as a CLI send WITHOUT ``--json`` runs it: the reply printed as plain text."""
    from types import SimpleNamespace

    from hermes_cli.harness_parts.persona.chat_events import _mission_chat_emit

    _mission_chat_emit(
        SimpleNamespace(json=False, stream=False),
        {"ok": True, "session_id": "sess-minted-9", "root_chat_session_id": "sess-minted-9",
         "turn_id": "cm-plain-1", "reply": "hello there"},
        plain="hello there",
    )
    return 0


# Mutation: drop ``note_turn_payload(data)`` from ``_mission_chat_emit`` (or read only the
# stdout tail in ``_record_turn_settle``) -> the settle records turn_id and session_id null.
def test_a_plain_new_session_send_settles_with_its_turn_and_minted_root():
    argv = ["harness", "mission-chat", "message", "--new-session", "--client-message-id", "cm-plain-1", "hi"]
    with running_serve(dispatch=_plain_new_session_turn) as handle:
        with client(handle, name="launcher") as (connection, _hello):
            connection.send({"id": "turn-plain", "argv": argv})
            line = _read_until(connection, "line")
            assert line["line"] == "hello there"  # no JSON reached stdout
            assert _read_until(connection, "exit")["code"] == 0
            record = read_settle(settle_id_for("sess-minted-9", "cm-plain-1"))
    assert record is not None
    assert (record.session_id, record.turn_id) == ("sess-minted-9", "cm-plain-1")


@pytest.mark.parametrize("payload", [REFUSAL, {**REFUSAL, "ok": True, "error_kind": None}])
def test_exact_owner_survives_outbox_read_retry_and_ack(payload):
    outcome = settles.outcome_from_payload(payload)
    record = record_settle(client_message_id=CMID, session_id=SESSION,
        request_id="owner-test", exit_code=0 if payload["ok"] else 1, outcome=outcome)
    assert read_settle(record.settle_id) == record
    assert record.frame()["persona_instance_id"] == payload["persona_instance_id"]
    assert record.frame()["persona_id"] == payload["persona_id"]
    retry = record_settle(client_message_id=CMID, session_id=SESSION,
        request_id="retry", exit_code=0, outcome=TurnOutcome(persona_instance_id="wrong-sibling"))
    assert retry == record
    assert ack_settle(record.settle_id) is True
    assert read_settle(record.settle_id).persona_instance_id == payload["persona_instance_id"]


def test_missing_owner_stays_unknown_instead_of_borrowing_a_persona_default():
    outcome = settles.outcome_from_payload({"session_id": SESSION, "turn_id": "turn-old"})
    record = record_settle(client_message_id=CMID, session_id=SESSION,
        request_id="old-runtime", exit_code=0, outcome=outcome)
    assert record.frame()["persona_instance_id"] is None
    assert record.frame()["persona_id"] is None


# ── RT-FU-A-TURN-SETTLE-CARRIES-THE-PROVIDERS-REFUSAL: the settle carries the provider's reason ──
#
# Seen live 2026-11-21: a turn refused before it was sent (`api_key_control_character`) whose stream then
# went quiet reached Eternia only through its settle, and the settle carried class and summary only, so the
# composer said "send again to retry" with no refusal card. The settle now copies the terminal payload's
# `provider_refusal` block (its one owner is `ProviderRefusal.as_dict()`), redacted, without
# `resets_in_seconds`.
#
# Killing mutations (run 2026-11-21): `_outcome_from` not reading the block (`provider_refusal=None`) ->
# test_a_settle_for_a_turn_refused_before_sending_names_the_refusal_block red; `frame()` sending the key
# always -> test_a_settle_with_no_refusal_sends_no_block red; storing `message` raw ->
# test_a_refusal_message_holding_a_key_is_stored_redacted red; keeping `resets_in_seconds` -> the first red.


def _refused_before_sending(**overrides):
    from agent_runtime.mission_chat_outcome import ProviderRefusal

    fields = {"status_code": 0, "provider": "anthropic", "model": "claude-test",
              "failure_reason": "api_key_control_character",
              "message": "The Anthropic key holds a control character, so the request was never sent.",
              "repair_hint": "Paste the key again in Settings > Providers.",
              "reset_at": "2999-01-01T00:00:00Z", **overrides}
    refusal = ProviderRefusal(**fields)
    block = refusal.as_dict()
    assert "resets_in_seconds" in block  # positive control: the payload carries the relative form
    return {"ok": False, "error_kind": "chat_turn_provider_unavailable", "next_expected": "fix the key",
            "session_id": SESSION, "turn_id": "turn-refused", "provider_refusal": block}


def test_a_settle_for_a_turn_refused_before_sending_names_the_refusal_block():
    payload = _refused_before_sending()

    def _turn(argv):
        sys.stdout.write(json.dumps(payload) + "\n")
        return 1

    with running_serve(dispatch=_turn) as handle:
        with client(handle, name="launcher") as (connection, _hello):
            connection.send({"id": "turn-refused", "argv": TURN_ARGV})
            assert _read_until(connection, "exit")["code"] == 1
            settled = _read_until(connection, "turn_settled")
    expected = {key: value for key, value in payload["provider_refusal"].items() if key != "resets_in_seconds"}
    assert settled["provider_refusal"] == expected
    assert settled["provider_refusal"]["failure_reason"] == "api_key_control_character"
    assert settled["provider_refusal"]["reset_at"] == "2999-01-01T00:00:00Z"
    # Durable, and it reads back the same after a re-read (a re-push sends the stored copy).
    stored = read_settle(settle_id_for(SESSION, CMID))
    assert stored.provider_refusal == expected
    assert stored.frame()["provider_refusal"] == expected


def test_a_settle_with_no_refusal_sends_no_block():
    record = record_settle(client_message_id=CMID, session_id=SESSION, request_id="plain", exit_code=0,
                           outcome=settles.outcome_from_payload({"ok": True, "session_id": SESSION}))
    assert record.provider_refusal is None
    assert "provider_refusal" not in record.frame()


def test_a_refusal_message_holding_a_key_is_stored_redacted():
    payload = _refused_before_sending(message=f"key {_LEAKED_KEY} rejected")
    outcome = settles.outcome_from_payload(payload)
    assert outcome.provider_refusal["message"]  # positive control: the text is kept, redacted
    assert _LEAKED_KEY not in json.dumps(outcome.provider_refusal)


def test_a_refusal_whose_redaction_fails_drops_its_free_text(monkeypatch):
    import agent.redact

    def _broken(*_args, **_kwargs):
        raise RuntimeError("redaction unavailable")

    monkeypatch.setattr(agent.redact, "redact_sensitive_text", _broken)
    block = settles.outcome_from_payload(_refused_before_sending()).provider_refusal
    assert "message" not in block and "repair_hint" not in block
    assert block["failure_reason"] == "api_key_control_character"  # the codes pass as they are


# ── RT-PKG-A-TURNS-SETTLE-NAMES-THE-ROOT-CHAT-IT-BELONGS-TO: the settle names the root chat ──
#
# A send can name its chat by the operator channel id (``<persona>::<root>``), which the turn adopts as
# its root; the settle's ``session_id`` is the session the send named, so Eternia mapped it to the chat on
# screen through the frame's chat history. The settle now names the root chat the turn resolved.
#
# Killing mutations (run 2026-12-03, lane w1127m-hmskillsreads): ``record_settle`` not storing the field ->
# test_a_channel_addressed_turns_settle_names_its_root_chat red; ``_outcome_from`` not reading the
# payload's root -> the same test red; the queued runner's root not passed ->
# test_a_queued_turns_settle_names_the_root_it_ran_on red.

CHANNEL_ROOT = "sess-root-chat-77"
CHANNEL_ARGV = ["harness", "mission-chat", "message", "--session-id", f"qa::{CHANNEL_ROOT}",
                "--client-message-id", "cm-channel-1", "--json", "hi"]


def _channel_addressed_turn(argv):
    """The real emit seam, as the turn answers a send that named its chat by the operator channel id."""
    from types import SimpleNamespace

    from hermes_cli.harness_parts.persona.chat_events import _mission_chat_emit

    _mission_chat_emit(
        SimpleNamespace(json=True, stream=False),
        {"ok": True, "session_id": CHANNEL_ROOT, "chat_session_id": CHANNEL_ROOT,
         "root_chat_session_id": CHANNEL_ROOT, "turn_id": "turn-channel-1", "reply": "hello"},
    )
    return 0


def test_a_channel_addressed_turns_settle_names_its_root_chat():
    with running_serve(dispatch=_channel_addressed_turn) as handle:
        with client(handle, name="launcher") as (connection, _hello):
            connection.send({"id": "turn-channel", "argv": CHANNEL_ARGV})
            assert _read_until(connection, "exit")["code"] == 0
            settled = _read_until(connection, "turn_settled")
    record = read_settle(settle_id_for(f"qa::{CHANNEL_ROOT}", "cm-channel-1"))
    assert record is not None
    # The session the send named, and the root chat the turn ran in.
    assert (record.session_id, record.root_chat_session_id) == (f"qa::{CHANNEL_ROOT}", CHANNEL_ROOT)
    assert settled["session_id"] == f"qa::{CHANNEL_ROOT}"
    assert settled["root_chat_session_id"] == CHANNEL_ROOT
    assert settles.settles_listing()["settles"][0]["root_chat_session_id"] == CHANNEL_ROOT


def test_a_queued_turns_settle_names_the_root_it_ran_on():
    from agent_runtime import chat_root_send_queue as queue
    from agent_runtime import chat_root_send_runner

    entry = queue.QueuedSend(root_session_id=CHANNEL_ROOT, client_message_id="cm-queued-1", seq=1,
                             queued_at="2026-12-03T00:00:00Z", args={})
    # A refusal envelope names no root; the runner's entry holds the root it ran on.
    chat_root_send_runner._settle(entry, 1, settles.outcome_from_payload(
        {"kind": "error", "error": {"code": "chat_lock_timeout", "message": "busy"}}))

    record = read_settle(settle_id_for(CHANNEL_ROOT, "cm-queued-1"))
    assert record.root_chat_session_id == CHANNEL_ROOT
    assert record.frame()["root_chat_session_id"] == CHANNEL_ROOT


def test_a_settle_whose_turn_named_no_root_says_none():
    record = record_settle(client_message_id="cm-no-root", session_id="qa::whatever", request_id="r",
                           exit_code=1, outcome=settles.outcome_from_payload({"kind": "error", "error": "x"}))

    assert record.root_chat_session_id is None
    assert record.frame()["root_chat_session_id"] is None
