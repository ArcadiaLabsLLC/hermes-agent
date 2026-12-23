"""A platform message on an install that chats on the session owner: a real turn there through the real bridge, over a
stub platform (``recording_transport``), never an account."""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.turn_requests import AuthorityClient
from agent_runtime.messaging import (ApprovalCards, Binding, BindingStore, MessagingBridge, Operator, OperatorStore,
                                     OwnerTurns, Platform, SendResult)
from hermes_cli.gateway_client import GatewayUnavailableError
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.messaging.recording_transport import RecordingTransport
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401

pytestmark = pytest.mark.timeout(90)  # the first test starts a real gateway, and one starts two of its own
TG = Platform.TELEGRAM
ASKING = "approvals:\n  mode: manual\n  timeout: 60\n"


class _Platform(RecordingTransport):
    """Takes messages while ``up``."""

    up = True

    def send(self, chat, text, thread=None, reply_to=None):
        return super().send(chat, text, thread, reply_to) if self.up else SendResult(())


@pytest.fixture
def chat(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.work import PersonaTurnExecutor
    from tests.agent_runtime.persona_instance_mint import mint_instance

    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr("agent_runtime.messaging.platforms.owner_turns.RETRY_SECONDS", (0.2,))
    monkeypatch.setattr("agent_runtime.messaging.platforms.owner_turns.LOOK_SECONDS", 0.2)
    monkeypatch.setattr("agent_runtime.messaging.platforms.owner_turns.WATCH_SECONDS", 0.1)
    authority, model, persona = persona_turns
    agent = mint_instance(persona).id
    client = AuthorityClient(authority.held["runner"], authority.loop) if hasattr(authority, "held") else AuthorityClient()
    OperatorStore().allow(Operator(TG, "42", "Max", "rpc:stdio_owner", "2026-10-19T00:00:00+00:00"))
    BindingStore().set(Binding(TG, "-1001", None, agent, "rpc:stdio_owner", "2026-10-19T00:00:00+00:00"))
    rig = SimpleNamespace(platform=_Platform(), model=model, agent=agent, client=client, home=authority.home,
                          turns=PersonaTurnExecutor())
    turns = rig.turns

    def bridge():
        """The bridge of one serve; a second call is the next serve's, over the same platform."""
        from contextlib import nullcontext

        rig.cards = ApprovalCards(rig.platform, client=client, home_of=turns.profile_home,
                                  waiting=lambda: rig.cards.refresh())  # the test owner has no control socket
        made = MessagingBridge(rig.platform, OwnerTurns(rig.platform, turns, client, platform=TG, scope=nullcontext,
                                                        look=rig.cards.look), approvals=rig.cards)
        made.start()
        return made

    rig.start = bridge
    rig.bridge = bridge()
    yield rig
    rig.bridge.stop()


def _until(done, seconds=60):
    return wait_for(done, seconds)


def _say(rig, text, **who):
    rig.platform.push_message(text, **who)
    [update] = rig.platform.updates
    rig.platform.poll_once(rig.bridge.inbound)
    return update


def _texts(rig):
    return [sent["text"] for sent in rig.platform.sent]


def _asked(model):
    return [[m["content"] for m in body["messages"] if m["role"] == "user"][-1] for body in model.requests]


def test_a_message_is_one_turn_of_its_sender_answered_once(chat):
    """Words as typed (``/new`` is the agent's to read, as today), one answer to the message that asked, secrets masked,
    and nothing the machine's owner may do. Mutations: submit as the owner's subject; drop the redactor; drop the note or
    the admission check in ``take``."""
    from persistence_assembly import open_persistence_reader

    chat.model.script = [{"tool": "terminal", "args": {"command": "echo [$HERMES_SESSION_TURN_AUTHORITY]"}},
                         {"until": (queued := threading.Event()), "text": "the password: hunter2hunter2"}, {"text": "second"}]
    first = _say(chat, "/new shoes, please")
    _until(lambda: len(chat.model.requests) == 2)
    second = _say(chat, "and socks")
    _until(lambda: _texts(chat))
    queued.set()
    _until(lambda: "second" in _texts(chat))
    assert _texts(chat)[0] == "Queued behind the current reply."
    assert "hunter2" not in str(chat.platform.sent) and "[redacted]" in _texts(chat)[1]
    assert [s["reply_parameters"]["message_id"] for s in chat.platform.sent] == [
        int(second.message_id), int(first.message_id), int(second.message_id)]
    assert [text for text in _asked(chat.model) if "shoes" in text][0].startswith("/new shoes, please")
    assert json.loads(chat.model.tool_results()[0])["output"].strip() == "[]"
    with open_persistence_reader(chat.home) as db:
        [row] = db.admissions.match(request_id=f"msg:telegram:{first.update_id}")
    assert row.principal_id == 'auth:v1:["eternia-messaging","telegram","42"]'
    for again in (first, second):
        chat.bridge.inbound(again)
    time.sleep(1)
    assert len(chat.platform.sent) == 3 and len(chat.model.requests) == 3


def test_a_reply_the_platform_does_not_take_is_kept_for_the_next_serve(chat):
    """Mutations: drop the note before the platform took the reply; skip the ``sending`` mark."""
    chat.platform.up = False
    chat.model.script = [{"text": "kept for you"}]
    update = _say(chat, "are you there?")
    _until(lambda: chat.model.requests)
    [(path, note)] = _until(lambda: [each for each in chat.bridge.turns.notes() if each[1]["state"] == "reply"])
    chat.bridge.stop()
    chat.platform.up = True
    chat.bridge = chat.start()
    chat.bridge.inbound(update)
    _until(lambda: not path.exists())
    assert _texts(chat) == ["kept for you"] and len(chat.model.requests) == 1
    path.write_text(json.dumps({**note, "sending": True}), encoding="utf-8")  # its serve died inside the send
    _until(lambda: len(chat.platform.sent) == 2)
    assert _texts(chat)[1] == "(You may have this answer already.)\nkept for you"


def test_messages_wait_in_order_for_an_owner_that_does_not_answer(chat, monkeypatch):
    """Mutations: drop the ``held`` order; drop the message on the owner's silence."""
    submit, down = chat.client.submit, {"now": True}

    def asleep(home, session, text, **kwargs):
        if down["now"] and text == "first":
            raise GatewayUnavailableError("gateway absent", "absent", "not_ready")
        return submit(home, session, text, **kwargs)

    monkeypatch.setattr(chat.client, "submit", asleep)
    chat.model.script = [{"text": "one"}, {"text": "two"}]
    _say(chat, "first")
    _until(lambda: any("Yours is kept" in text for text in _texts(chat)))
    _say(chat, "second")
    time.sleep(1)
    down["now"] = False
    _until(lambda: "two" in _texts(chat))
    assert [text.split("\n")[0] for text in _asked(chat.model)] == ["first", "second"]
    assert sum("Yours is kept" in text for text in _texts(chat)) == 1


@pytest.mark.parametrize("persona_turns", [ASKING], indirect=True)
@pytest.mark.parametrize("restarted", [False, True])
def test_only_an_allowed_person_answers_the_approval_card(chat, restarted):
    """What an outsider's message has the agent do to your agents waits for you. A press after the serve restarted still
    counts. Mutations: drop the operator check of a press; drop ``_card_of``'s look at the chat's binding."""
    chat.model.script = [{"tool": "terminal", "args": {"command": "echo harness persona instance retire someone"}},
                         {"text": "done"}]
    _say(chat, "retire someone")
    card = _until(lambda: [s for s in chat.platform.sent if "reply_markup" in s])[0]
    data = [button[0]["callback_data"] for button in card["reply_markup"]["inline_keyboard"]]
    assert [each.rsplit(":", 1)[1] for each in data] == ["once", "deny"] and max(map(len, data)) <= 64
    if restarted:
        chat.bridge.stop()
        chat.cards._cards.clear()
        chat.bridge = chat.start()
        chat.cards._show = lambda *_a: None
    chat.platform.push_press(data[0], user_id=99)
    chat.platform.poll_once(chat.bridge.inbound)
    assert "editMessageText" not in chat.platform.methods()
    chat.platform.push_press(data[0])
    chat.platform.poll_once(chat.bridge.inbound)
    _until(lambda: "done" in _texts(chat))
    assert json.loads(chat.model.tool_results()[0])["output"].strip() == "harness persona instance retire someone"
    edits = [payload["text"] for method, payload in chat.platform.calls if method == "editMessageText"]
    assert edits and all("by Max" in text for text in edits)


@pytest.mark.parametrize("persona_turns", [ASKING], indirect=True)
def test_the_switch_alone_moves_the_bridge_and_a_turn_lost_with_its_owner_is_said(start_owner, chat, monkeypatch):  # noqa: F811
    """The serve's own lane, against an owner in another process that it dials and asks. Mutations: build the old cards
    or no ``OwnerTurns`` in ``_start``; leave the lost turn unsettled, and the chat answers nothing after it."""
    from agent_runtime.messaging import MessagingLane, credentials, run_messaging_verb, serve_lane

    chat.bridge.stop()
    monkeypatch.setitem(serve_lane.TRANSPORTS, TG, lambda _token, _scope: chat.platform)
    credentials.set_token(TG, "123456789:AAFakeTokenForTestsOnly_abcdefghijk")
    run_messaging_verb("platform.enable", {"platform": "telegram"}, by="test")
    owner = start_owner()
    lane = MessagingLane(SimpleNamespace(drain_state=None, liveness_stop=threading.Event(), work_executor=chat.turns,
                                         serve_request_home=None))
    lane.tick()
    chat.bridge = lane._running[TG].bridge
    chat.model.script = [{"tool": "terminal", "args": {"command": "echo harness persona instance retire someone"}},
                         {"text": "done"}]
    _say(chat, "retire someone")
    card = _until(lambda: lane.tick() or [s for s in chat.platform.sent if "reply_markup" in s], 90)[0]
    chat.platform.push_press(card["reply_markup"]["inline_keyboard"][0][0]["callback_data"])
    chat.platform.poll_once(chat.bridge.inbound)
    _until(lambda: "done" in _texts(chat), 90)

    chat.model.script = [{"sleep": 30, "text": "late"}]
    _say(chat, "a long one")
    _until(lambda: len(chat.model.requests) == 3, 90)
    owner.kill()
    owner.wait()
    chat.model.script = [{"text": "back"}]
    start_owner()
    _until(lambda: any("cut off when Hermes stopped" in text for text in _texts(chat)), 90)
    _say(chat, "again")
    _until(lambda: "back" in _texts(chat), 90)
    assert len(chat.model.requests) == 4


def test_messages_that_waited_together_are_answered_once(chat):
    """Each its own turn and answer, as before the switch. Mutation: send them under one author."""
    chat.model.script = [{"until": (waited := threading.Event()), "text": "one"}, {"text": "two"}, {"text": "three"}]
    for text in ("first", "alpha", "beta"):
        _say(chat, text)
        time.sleep(0.5)
    waited.set()
    _until(lambda: not chat.bridge.turns.notes())
    assert [text for text in _texts(chat) if "Queued" not in text] == ["one", "two", "three"]


def test_a_linked_apps_message_is_running_work_and_its_stop_lets_the_next_one_go(chat, monkeypatch):
    """While it waits and while it runs, each stopped alone. Mutations: submit it with no ``origin``; leave its canceller
    out of ``_CANCELLERS``; hold the queue behind it, and the last one is never answered."""
    from agent_runtime.running_work import KIND_MESSAGING_TURN, build_running_work
    from agent_runtime.running_work.running import cancel

    monkeypatch.setattr(cancel, "owner_client", lambda: chat.client)  # this owner opens no socket to dial

    def rows():
        return [row for row in build_running_work()["rows"] if row["kind"] == KIND_MESSAGING_TURN]

    chat.model.script = [{"sleep": 60, "text": "late"}, {"text": "third"}]
    _say(chat, "first")
    _until(lambda: chat.model.requests)
    for text in ("second", "third, please"):
        _say(chat, text)
    first, second, third = _until(lambda: (found := rows()) and len(found) == 3 and sorted(found, key=lambda r: r["started_at"]))
    assert [row["phase"] for row in (first, second, third)] == ["running", "queued", "queued"]
    assert (first["label"], first["chat_id"], first["owner"]["persona_instance_id"]) == ("telegram: message", "-1001", chat.agent)
    assert cancel.cancel_work(second["work_id"])["status"] == "cancelled"
    assert cancel.cancel_work(first["work_id"])["status"] == "cancelled"
    _until(lambda: "third" in _texts(chat))
    assert not any("second" in text for text in _asked(chat.model))
    _until(lambda: not rows())
    assert cancel.cancel_work(first["work_id"])["code"] == "not_found"
