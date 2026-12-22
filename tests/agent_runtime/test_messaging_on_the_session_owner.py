"""A platform message on an install that chats on the session owner: a real turn there through the real bridge, over a
stub platform (``recording_transport``), never an account."""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import AuthorityClient
from agent_runtime.messaging import (Binding, BindingStore, MessagingBridge, Operator, OperatorStore, OwnerApprovalCards,
                                     OwnerTurns, Platform, SendResult)
from hermes_cli.gateway_client import GatewayUnavailableError
from tests.agent_runtime.messaging.recording_transport import RecordingTransport
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401

pytestmark = pytest.mark.timeout(240)  # each test cold-starts a real gateway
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
        from functools import partial

        rig.cards = OwnerApprovalCards(rig.platform, client=client, home_of=turns.profile_home,
                                       waiting=lambda: rig.cards.refresh())  # the test owner has no control socket
        made = MessagingBridge(rig.platform, turns, approvals=rig.cards,
                               owner_turns=partial(OwnerTurns, client=client, scope=nullcontext, look=rig.cards.look))
        made.start()
        return made

    rig.start = bridge
    rig.bridge = bridge()
    yield rig
    rig.bridge.stop()


def _until(done, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := done():
            return found
        time.sleep(0.05)
    raise AssertionError("it never came")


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
                         {"sleep": 2, "text": "the password: hunter2hunter2"}, {"text": "second"}]
    first = _say(chat, "/new shoes, please")
    _until(lambda: len(chat.model.requests) == 2)
    second = _say(chat, "and socks")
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
    [(path, note)] = _until(lambda: [each for each in chat.bridge._on_the_owner.notes() if each[1]["state"] == "reply"])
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
    from agent_runtime.chat_turn import chat_root_send_queue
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
    assert not list(chat_root_send_queue.chat_root_send_queue_dir().glob("*"))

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
    chat.model.script = [{"sleep": 3, "text": "one"}, {"text": "two"}, {"text": "three"}]
    for text in ("first", "alpha", "beta"):
        _say(chat, text)
        time.sleep(0.5)
    _until(lambda: not chat.bridge._on_the_owner.notes())
    assert [text for text in _texts(chat) if "Queued" not in text] == ["one", "two", "three"]


def _build(until):
    """Work left in the background that ends once the file is there."""
    return {"tool": "terminal", "args": {"command": f"until [ -e {until} ]; do sleep 0.1; done; echo BUILT",
                                         "background": True, "notify_on_complete": True}}


def test_a_background_answer_goes_where_its_message_came_from_once(chat, tmp_path):
    """Work left behind by two messages ends while a third is answered: the owner says both results in one turn.
    Mutations: drop the follow; keep what ended waiting; name the answer's note for the message."""
    build = _build(tmp_path / "go")
    chat.model.script = [build, {"text": "started one"}, build, {"text": "started two"},
                         {"sleep": 15, "text": "third"}, {"text": "BOTH ARE BUILT, password: hunter2hunter2"}]
    for text, answer in (("build one", "started one"), ("build two", "started two")):
        _say(chat, text)
        _until(lambda: answer in _texts(chat))
    _say(chat, "chat on")
    _until(lambda: len(chat.model.requests) == 5)
    (tmp_path / "go").touch()
    [later] = _until(lambda: [text for text in _texts(chat) if "BOTH ARE BUILT" in text])
    assert "hunter2" not in later
    assert len(chat.model.requests) == 6 and str(chat.model.requests[-1]["messages"][-1]).count("BUILT") >= 2
    _until(lambda: {note["state"] for _path, note in chat.bridge._on_the_owner.notes()} == {"done"})
    chat.bridge.stop()
    chat.bridge = chat.start()
    time.sleep(2)
    assert sum("BOTH ARE BUILT" in text for text in _texts(chat)) == 1


@pytest.mark.parametrize("here", [True, False])
def test_a_result_answered_with_a_message_is_not_told_twice_nor_the_others_words(chat, here, tmp_path):
    """A result still waiting when a message comes is answered in that message's turn. Mutation: send the words
    whoever wrote."""
    from gateway.owner_identity import host_owner_subject

    chat.model.script = [_build(tmp_path / "go"), {"text": "started"}, {"sleep": 15, "text": "third"}, {"text": "private and BUILT"}]
    _say(chat, "build")
    _until(lambda: "started" in _texts(chat))
    [(_path, note)] = chat.bridge._on_the_owner.notes()
    _say(chat, "chat on")
    _until(lambda: len(chat.model.requests) == 3)
    (tmp_path / "go").touch()
    time.sleep(6)  # the work ends while that is answered
    if here:
        _say(chat, "and?")
    else:
        chat.client.submit(chat.home, note["root"], "a question of my own", subject=host_owner_subject(),
                           submission_id="typed", turn_author={"id": "me", "name": "Me"})
    _until(lambda: not chat.bridge._on_the_owner.notes() or any("later" in p.name for p, _n in chat.bridge._on_the_owner.notes()))
    time.sleep(2)
    assert len(chat.model.requests) == 4
    assert _texts(chat).count("private and BUILT") == int(here)
    assert sum("agent's own chat" in text for text in _texts(chat)) == int(not here)
