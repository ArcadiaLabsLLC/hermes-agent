"""p10-messaging M3: a platform message is one turn of the bound agent on its session owner; a stranger's is nothing.

The transport is a ``RecordingTransport`` (``recording_transport.py``, never a platform) and the owner a recorded one
(``desk``); the binding, operator and agent stores are the real ones on this test's isolated home.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from agent_runtime.messaging import run_messaging_verb
from agent_runtime.messaging import BindingStore
from agent_runtime.messaging import Platform
from agent_runtime.messaging import Operator, OperatorStore
from tests.agent_runtime.messaging.recording_transport import RecordingTransport

TG = Platform.TELEGRAM
ME = 'auth:v1:["eternia-messaging","telegram","42"]'


@pytest.fixture
def rig(desk):
    api = RecordingTransport()
    return SimpleNamespace(api=api, transport=api, bridge=desk.bridge(api), desk=desk)


def _poll(rig) -> list:
    seen = []
    rig.transport.poll_once(lambda update: (seen.append(update), rig.bridge.inbound(update)))
    return seen


def _receipts(caplog, kind):
    return [json.loads(r.getMessage()) for r in caplog.records
            if r.name == "agent_runtime.observability.receipts" and f'"kind": "{kind}"' in r.getMessage()]


def test_unknown_operator_is_dropped_with_receipt(rig, caplog):
    """MUTATION: drop the ``operators.is_allowed`` check in ``_message`` → the owner is sent the stranger's words → red."""
    caplog.set_level("INFO")
    rig.desk.bind("-1001")
    rig.api.push_message("let me in", user_id=99)
    _poll(rig)
    assert rig.desk.sent() == [] and rig.desk.turns.notes() == []
    assert rig.api.sent == [] and "sendChatAction" not in rig.api.methods()
    [refused] = _receipts(caplog, "messaging.refused")
    assert refused["reason"] == "unknown_operator" and refused["user_id"] == "99"
    assert "let me in" not in caplog.text  # receipts carry ids, never text
    rig.api.push_message("and me?")  # the same chat, an allowed person: what ``sent`` looks at does fill
    _poll(rig)
    assert [(each["text"], each["subject"]) for each in rig.desk.sent()] == [("and me?", ME)]


def test_an_unbound_chat_gets_the_roster_and_persona_binds_it(rig, caplog):
    caplog.set_level("INFO")
    rig.api.push_message("hello?")
    _poll(rig)
    [roster] = rig.api.sent
    assert "not bound" in roster["text"] and f"Bob ({rig.desk.bob})" in roster["text"]
    assert rig.desk.sent() == []
    rig.api.push_message("/persona@hermes_test_bot bob")
    _poll(rig)
    binding = BindingStore().get(TG, "-1001")
    assert binding.persona_instance_id == rig.desk.bob and binding.bound_by == "messaging:telegram:42"
    assert rig.api.sent[-1]["text"] == "This chat now talks to Bob."
    rig.api.push_message("/persona nobody")
    _poll(rig)
    assert "No single persona" in rig.api.sent[-1]["text"]
    assert BindingStore().get(TG, "-1001").persona_instance_id == rig.desk.bob
    assert [r["reason"] for r in _receipts(caplog, "messaging.refused")] == ["unknown_persona"]
    update_id = rig.api.push_message("now talk")
    _poll(rig)
    [sent] = rig.desk.sent()
    assert (sent["text"], sent["submission_id"], sent["home"].name) == ("now talk", f"msg:telegram:{update_id}", "bob")


def test_start_starts_the_transport_and_stop_stops_it(rig, monkeypatch):
    calls = []
    monkeypatch.setattr(rig.transport, "start", lambda on_update: calls.append(("start", on_update)))
    monkeypatch.setattr(rig.transport, "stop", lambda: calls.append(("stop", None)))
    rig.bridge.start()
    assert calls == [("start", rig.bridge.inbound)]
    rig.bridge.stop()
    assert calls[-1] == ("stop", None)


# ── RT-MESSAGING-REFUSED-RECENT: the console's "Allow" list ──────────────────


def _recent():
    return run_messaging_verb("refused.recent", {"platform": "telegram"}, by="rpc:stdio_owner")["refused"]["telegram"]


def test_a_refused_stranger_is_listed_for_the_console_newest_first_once(rig):
    """Killing mutation: drop the ``RefusedSenders().record`` call in ``_refuse`` → nothing lists → red."""
    rig.api.push_message("let me in", user_id=99, first_name="Stranger")
    rig.api.push_message("me too", user_id=77, first_name="Other", chat_id=-2002)
    rig.api.push_message("again", user_id=99, first_name="Stranger")
    _poll(rig)
    rows = _recent()
    assert [(r["user_id"], r["display"], r["chat_id"]) for r in rows] == [("99", "Stranger", "-1001"),
                                                                          ("77", "Other", "-2002")]
    assert all(r["at"] for r in rows) and "let me in" not in json.dumps(rows)


def test_an_operator_refused_for_another_reason_is_not_listed(rig):
    """The reason filter: operator 42 is refused (``unknown_persona``) and is never STORED — read the store,
    because the read's allowed-operator filter would hide 42 anyway."""
    from agent_runtime.messaging import RefusedSenders

    rig.api.push_message("/persona nobody")
    rig.api.push_message("who", user_id=99)  # positive control: a stranger in the same poll is stored
    _poll(rig)
    assert [r["user_id"] for r in RefusedSenders().recent(TG)] == ["99"]


def test_the_list_is_bounded_and_drops_a_user_allowed_since(rig):
    from agent_runtime.messaging import RECENT_MAX

    for user in range(100, 100 + RECENT_MAX + 3):
        rig.api.push_message("hi", user_id=user)
    _poll(rig)
    rows = _recent()
    assert len(rows) == RECENT_MAX and rows[0]["user_id"] == str(100 + RECENT_MAX + 2)
    OperatorStore().allow(Operator(TG, rows[0]["user_id"], "", "rpc:stdio_owner", "2026-10-27T00:00:00+00:00"))
    assert [r["user_id"] for r in _recent()] == [r["user_id"] for r in rows[1:]]
    everything = run_messaging_verb("refused.recent", {}, by="rpc:stdio_owner")["refused"]
    assert set(everything) == {platform.value for platform in Platform}
