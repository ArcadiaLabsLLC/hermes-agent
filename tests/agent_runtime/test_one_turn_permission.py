"""A chat permission a person gives for a number of replies, on upstream's session authority (real authority turns)."""

from __future__ import annotations

import asyncio
import contextvars
import json
import threading
import uuid

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401 - an agent's older chats in the chat head
from tests.agent_runtime.test_authority_turn_requester import _PEER, _owner

pytestmark = pytest.mark.timeout(60)  # a real gateway start and up to six turns
ONE_AGENT = True  # each test has a chat of its own, and a grant is a chat's
#: What the bounded tier, this install's default here, does not offer.
WIDE = "skill_manage"
#: What a read-only chat is not offered and an unbounded one is, or a bounded one of an agent given it back.
WRITES = "terminal"


@pytest.fixture
def grants(persona_turns, request):  # noqa: F811
    """``(authority, model, set, left)`` on an install whose chats are bounded, its own person sending; a parameter adds to its config."""
    from agent_runtime.chat_tools import ChatToolPermissionStore

    authority, model, _persona = persona_turns
    authority.identity = _owner()
    config = authority.home.parent.parent / "config.yaml"
    before = config.read_text(encoding="utf-8") if config.exists() else ""
    config.write_text(before + "\nagent_runtime:\n  tool_permissions: {default_mode: bounded}\n"
                      + getattr(request, "param", ""), encoding="utf-8")
    store = ChatToolPermissionStore()

    def allow(chat, mode="unbounded", **count):
        store.set(persona_id="neko", session_id=chat, mode=mode, reason="test", **(count or {"turns_remaining": 1}))

    def left(chat):
        record = store.get(persona_id="neko", session_id=chat)
        return record.mode, record.turns_remaining

    return authority, model, allow, left


def _offered(model):
    return WIDE in model.tools(-1)


def _replying(authority, model, chat):
    """A turn of ``chat`` that waits for the model's answer, and what lets the answer go."""
    release, asked = threading.Event(), len(model.requests)
    model.script = [{"text": "slow", "held": release}]
    turn = threading.Thread(target=authority.turn, args=("now",), kwargs={"session_id": chat})
    turn.start()
    wait_for(lambda: len(model.requests) > asked, 30, what="the turn's request")
    return turn, release


def test_a_grant_for_one_reply_is_gone_after_it(grants):
    authority, model, allow, left = grants
    chat = authority.turn("hello").session_id
    assert not _offered(model)
    allow(chat)
    turn, release = _replying(authority, model, chat)
    assert left(chat) == ("profile_default", 0)  # already spent while it runs: an owner that dies now has spent it
    release.set()
    turn.join(60)
    assert _offered(model)
    assert authority.turn("and now", session_id=chat).outcome == "completed"
    assert not _offered(model)


def _together(authority, chat, release, *texts):
    """Messages sent at once: the first runs until ``release``, the rest wait for it and are answered together."""

    async def send():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=chat)
        sent = [await rpc("prompt.submit", session_id=chat, text=text, submission_id=uuid.uuid4().hex) for text in texts]
        release.set()
        for one in sent:
            for _ in range(1200):
                receipt = await rpc("prompt.receipt", session_id=chat, admission_id=one["admission_id"])
                if receipt["status"] == "terminal":
                    break
                await asyncio.sleep(0.05)
            assert receipt.get("outcome") == "completed", receipt

    authority.run(send())


def test_waiting_messages_answered_together_spend_one(grants):
    authority, model, allow, left = grants
    chat = authority.turn("hello").session_id
    allow(chat, turns_remaining=3)
    release, asked = threading.Event(), len(model.requests)
    model.script = [{"text": "slow", "held": release}]
    _together(authority, chat, release, "one", "two", "three")
    assert len(model.requests) - asked == 2, "the waiting two were not answered together"
    assert left(chat) == ("unbounded", 1)


def test_a_turn_no_person_sent_neither_uses_nor_spends_the_grant(grants, tmp_path):
    from agent_runtime.turn_requests.run_record import run_record_path

    authority, model, allow, left = grants
    chat = authority.turn("hello").session_id
    allow(chat)
    record = run_record_path("sched:daily:1")
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"submission_id": "sched:daily:1"}), encoding="utf-8")
    senders = [("sched:daily:1", _owner()), (None, _PEER)]
    for submission_id, identity in senders:
        authority.identity = identity
        assert authority.turn("work", session_id=chat, submission_id=submission_id).outcome == "completed"
        assert not _offered(model) and left(chat) == ("unbounded", 1), submission_id
    authority.identity = _owner()
    # A result that comes back on its own starts a turn of its own: not the next reply either.
    model.script = [{"tool": "terminal", "args": {
        "command": f"until [ -e {tmp_path}/now ]; do sleep 0.1; done; echo ended", "background": True,
        "notify_on_complete": True}}, {"text": "I will wait"}]
    assert authority.turn("start it", session_id=chat).outcome == "completed"
    assert _offered(model) and left(chat) == ("profile_default", 0)
    allow(chat)
    (tmp_path / "now").touch()
    wait_for(lambda: "ended\\n" in json.dumps(model.requests[-1]["messages"][-1]), 40, interval=0.2, what="the result's turn")
    assert not _offered(model) and left(chat) == ("unbounded", 1)


@pytest.mark.parametrize("grants", ["  personas: {neko: {chat_lane_restore_toolsets: [terminal]}}\n"], indirect=True)
def test_a_narrower_choice_holds_every_turn_and_is_spent_when_a_persons_turn_ends(grants):
    authority, model, allow, left = grants
    chat = authority.turn("hello").session_id
    allow(chat, "read_only")
    authority.identity = _PEER
    authority.turn("work", session_id=chat)
    assert WRITES not in model.tools(-1) and left(chat) == ("read_only", 1)
    authority.identity = _owner()
    turn, release = _replying(authority, model, chat)
    assert left(chat) == ("read_only", 1)  # an owner that dies now leaves the chat narrow
    release.set()
    turn.join(60)
    assert WRITES not in model.tools(-1) and left(chat) == ("profile_default", 0)
    authority.turn("and now", session_id=chat)
    assert WRITES in model.tools(-1)
    allow(chat, "read_only")  # what is chosen while a reply runs is for the next one
    turn, release = _replying(authority, model, chat)
    allow(chat)
    release.set()
    turn.join(60)
    assert left(chat) == ("unbounded", 1)


def test_a_grant_with_an_end_holds_until_then_and_one_whose_end_cannot_be_read_is_over(grants):
    from agent_runtime.chat_tools import set_chat_permission

    authority, model, allow, _left = grants
    chat = authority.turn("hello").session_id
    for count, wide in (({"expires_at": "2999-01-01T00:00:00Z"}, True), ({"expires_at": "2020-01-01T00:00:00Z"}, False),
                        ({"expires_at": "soon"}, False)):
        allow(chat, **count)
        authority.turn("now", session_id=chat)
        assert _offered(model) is wide, count
    for seconds, wide in ((600, True), (0, False)):
        set_chat_permission("neko", None, session_id=chat, mode="unbounded", ttl_seconds=seconds)
        authority.turn("now", session_id=chat)
        assert _offered(model) is wide, seconds


def test_a_helper_loses_the_wider_right_when_its_turn_ends(grants, monkeypatch):
    """What a tool call sees in the context a helper copies from its turn, while that turn runs and after it."""
    from agent_runtime.chat_tools import ChatToolPermissionStore, blocked_call_message
    from agent_runtime.tool_guards.terminal_envelope import envelope_decision
    from tools.registry import registry

    authority, model, allow, _left = grants
    chat, copied, during = authority.turn("hello").session_id, [], []

    def may():
        return blocked_call_message(WIDE, session_id="helper") is None, envelope_decision("git push").outcome

    def handler(*_args, **_kwargs):
        copied.append(contextvars.copy_context())
        during.append(may())
        return "read"

    monkeypatch.setattr(registry.get_entry("read_file"), "handler", handler)
    allow(chat)
    model.script = [{"tool": "read_file", "args": {"path": "x"}}, {"text": "done"}]
    authority.turn("now", session_id=chat)
    assert during == [(True, "granted")]
    assert copied[0].run(may) == (False, "refuse")
    # Of a chat on read only: held as the chat is, a tool made after the turn too.
    ChatToolPermissionStore().set(persona_id="neko", session_id=chat, mode="read_only", reason="test")
    allow(chat)
    model.script = [{"tool": "read_file", "args": {"path": "x"}}, {"text": "done"}]
    authority.turn("now", session_id=chat)
    assert during[1:] == [(True, "granted")]
    held = [copied[1].run(blocked_call_message, name, session_id="helper") is None for name in ("skill_view", "made_later")]
    assert held == [True, False]


def test_a_compressed_chat_keeps_what_was_left_and_the_persons_other_choices(grants, monkeypatch):
    from agent_runtime.chat_tools import approval_policy_mode
    from agent_runtime.chat_settings import SessionControlStore
    from tools.registry import registry
    from persistence_assembly import open_persistence_reader

    authority, model, allow, left = grants
    chat = authority.turn("hello").session_id
    allow(chat, "read_only", turns_remaining=9)
    SessionControlStore().update(chat, "approval_mode", "manual")
    for turn in range(7):
        if turn == 6:  # a tool call that leaves the model full: compressed inside the turn
            model.script = [{"tool": "read_file", "args": {"path": "x"}, "prompt_tokens": 120000}, {"text": "done"}]
        authority.turn("word " * 4000, session_id=chat)
    with open_persistence_reader(authority.home) as db:
        assert len(db.lineage.lineage(chat)) == 2, "the chat was not compressed"
    asks = []

    def handler(*_args, **_kwargs):
        asks.append(approval_policy_mode())
        return "read"

    monkeypatch.setattr(registry.get_entry("skills_list"), "handler", handler)
    model.script = [{"tool": "skills_list", "args": {}}, {"text": "done"}]
    assert authority.turn("go on", session_id=chat).outcome == "completed"
    # MUTATION: name the chat by its last part and it falls back to its agent's own.
    assert asks == ["manual"]
    assert left(chat) == ("read_only", 1)


@pytest.mark.parametrize("compressed", [False, True])
def test_a_moved_chat_keeps_what_was_left(grants, older, compressed, monkeypatch):  # noqa: F811
    from agent_runtime.chat_tools import approval_policy_mode
    from agent_runtime.chat_settings import SessionControlStore
    from agent_runtime.old_chats import adopt_chat
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_session
    from tools.registry import registry

    authority, model, allow, left = grants
    head, (chat, _retired) = older
    if compressed:  # by the engine it comes from: its words go on in a part that names it as its root
        with open_persistence(profile_scope(home=head)) as db:
            config = db.sessions.get(chat).model_config
            db.sessions.end(chat, "compression")
            seed_session(db, f"{chat}_part2", "agent_runtime_persona_chat", parent_session_id=chat, model_config=config)
            db.messages.append(f"{chat}_part2", NewMessage(role="user", content="remember the harbour"))
    allow(chat, turns_remaining=2)
    SessionControlStore().update(chat, "approval_mode", "manual")
    asks = []
    monkeypatch.setattr(registry.get_entry("skills_list"), "handler",
                        lambda *_a, **_k: asks.append(approval_policy_mode()) or "read")
    assert adopt_chat(authority.home, chat)
    for wide, remaining in ((True, ("unbounded", 1)), (True, ("profile_default", 0)), (False, ("profile_default", 0))):
        model.script = [{"tool": "skills_list", "args": {}}, {"text": "done"}]
        assert authority.turn("go on", session_id=chat).outcome == "completed"
        assert (_offered(model), left(chat)) == (wide, remaining)
    assert asks == ["manual"] * 3 and ("harbour" in json.dumps(model.requests[-1]["messages"])) is compressed
