"""p10-messaging M4: an approval a bound chat waits on becomes one platform card, and the card says how it ended.

A ``RecordingTransport`` (never a platform), the real binding and operator stores on this test's isolated home, and an
owner that only holds its open approvals. Who may press, on a real owner: ``test_messaging_on_the_session_owner``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_settings import APPROVAL_CHOICES
from agent_runtime.messaging import ApprovalCards, Binding, BindingStore, MessagingBridge, Operator, OperatorStore, Platform
from tests.agent_runtime.messaging.recording_transport import RecordingTransport

TG, AT = Platform.TELEGRAM, ("rpc:stdio_owner", "2026-10-19T00:00:00+00:00")
ALICE, BOB = "persona_chat_root_alice", "persona_chat_root_bob"  # only Alice's agent is bound to a chat


class _Owner:
    def __init__(self):
        self.open, self.answered = {ALICE: {}, BOB: {}}, []

    def ask(self, chat, approval_id):
        self.open[chat][approval_id] = {"prompt_id": approval_id, "kind": "approval", "command": "rm -rf build"}

    def waiting(self):
        return {chat for chat, prompts in self.open.items() if prompts}

    def prompts(self, _home, chat):
        return list(self.open[chat].values())

    def answer_approval(self, _home, chat, approval_id, choice):
        self.answered.append((chat, approval_id, choice))
        return self.open[chat].pop(approval_id, None) is not None


@pytest.fixture
def rig(tmp_path):
    api, owner = RecordingTransport(), _Owner()
    cards = ApprovalCards(api, client=owner, home_of=lambda _agent: tmp_path, waiting=owner.waiting,
                          current_root={"inst-alice": ALICE, "inst-bob": BOB}.get)
    OperatorStore().allow(Operator(TG, "42", "Max", *AT))
    BindingStore().set(Binding(TG, "-1001", None, "inst-alice", *AT))
    cards.refresh()
    return SimpleNamespace(api=api, owner=owner, cards=cards, bridge=MessagingBridge(api, None, roster=list, approvals=cards))


def _press(rig, data, user_id=42):
    rig.api.push_press(data, user_id=user_id, message_id=7)
    rig.api.poll_once(rig.bridge.inbound)


def _edits(rig):
    return [payload["text"] for method, payload in rig.api.calls if method == "editMessageText"]


def test_a_bound_chats_approval_is_one_card_with_upstreams_choices_and_no_other_chats_is(rig):
    """MUTATION: the card spells its own buttons (adds ``always``) → red. ``refresh`` keeps
    the chats no binding reaches any more → the third is shown → red."""
    from gateway.platforms.base_exec_approval import ea_action_labels, ea_header_text

    rig.owner.ask(ALICE, "r1")
    rig.owner.ask(BOB, "r2")
    rig.cards.look()
    rig.cards.look()
    [card] = rig.api.sent
    labels = ea_action_labels()
    assert [(b["text"], b["callback_data"]) for row in card["reply_markup"]["inline_keyboard"] for b in row] == [
        (labels[choice], f"ap:r1:{choice}") for choice in labels if choice in APPROVAL_CHOICES]
    assert card["text"].startswith(ea_header_text()) and "rm -rf build" in card["text"]
    BindingStore().clear(TG, "-1001")
    assert rig.cards.refresh() == set()
    rig.owner.ask(ALICE, "r3")
    rig.cards.look()
    assert len(rig.api.sent) == 1


def test_only_an_operators_press_answers_and_the_card_names_who_did(rig):
    """MUTATION: drop the ``operators.is_allowed`` check in ``on_callback`` → the stranger's press answers → red."""
    rig.owner.ask(ALICE, "r1")
    rig.cards.look()
    _press(rig, "ap:r1:once", user_id=99)
    assert rig.owner.answered == [] and _edits(rig) == []
    assert any(m == "answerCallbackQuery" and p.get("text") == "Not allowed." for m, p in rig.api.calls)
    _press(rig, "ap:r2:once")  # another chat's, or none
    assert rig.owner.answered == []
    _press(rig, "ap:r1:deny")
    rig.cards.look()
    assert rig.owner.answered == [(ALICE, "r1", "deny")] and _edits(rig) == ["Denied by Max."]


@pytest.mark.parametrize("waited", [False, True])
def test_a_wait_that_ended_elsewhere_edits_the_card(rig, monkeypatch, waited):
    from gateway.platforms.base_exec_approval import approval_timeout_seconds, format_approval_timed_out_notice

    monkeypatch.setattr("agent_runtime.messaging.platforms.approvals._wait_seconds", lambda: 0.0 if waited else 60.0)
    rig.owner.ask(ALICE, "r1")
    rig.cards.look()
    rig.owner.open[ALICE].clear()
    rig.cards.look()
    assert _edits(rig) == [format_approval_timed_out_notice(approval_timeout_seconds()) if waited
                           else "Answered from another surface."]
