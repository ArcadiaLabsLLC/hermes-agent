"""What a chat begins with (``runtime.persona.chat.begin``): kept once however often it is sent, never on a chat a
person wrote in, never by another account, and a story stays one in every chat that goes on from it."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from agent_runtime.chat_settings import chat_beginning, is_story
from agent_runtime.chats import child_model_config, owner_row, row_metadata
from agent_runtime.upstream_doors import session_db_execute_write
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.placed_agent import OTHER, OWNER, PERSONA, chat_head, placed_agent, qa_persona, rpc  # noqa: F401  (fixtures)
from tests.agent_runtime.test_instance_history import create

STORY = {"story": True, "opening": "You wake in a tent.", "lore": ["lore_1", "lore_2"]}


@pytest.fixture
def chat(placed_agent):  # noqa: F811
    return create(placed_agent, "begin")


@pytest.fixture
def db():
    with chat_store() as store:
        yield store


def begin(chat, account=OWNER, **facts):
    reply = rpc("runtime.persona.chat.begin", {"session_id": chat, "client_scope": account, **facts})
    return reply["result"]["begins"] if "result" in reply else reply["error"]["data"]["reason"]


def kept(db, chat):
    config = db.sessions.get(chat).model_config
    return {key: config[key] for key in ("story", "begins") if key in config}


def sent(db, chat, status="queued", **payload):
    """A message of the session owner's that waits for its turn or runs."""
    session_db_execute_write(db, lambda conn: conn.execute(
        "INSERT INTO session_admissions(admission_id,request_id,principal_id,target_session_id,lineage_json,payload_json,"
        "payload_digest,intent,status,owner_epoch,generation) VALUES(?,?,'p',?,'[]',?,'d','queue',?,1,1)",
        ((each := uuid4().hex), each, chat, json.dumps({"text": "hi", **payload}), status)))


def test_the_facts_are_kept_once_and_only_by_the_chats_account(chat, db):
    for account, facts, reason in [
        (OTHER, STORY, "conversation_owner_changed"), (OWNER, {"scene": "x"}, "invalid_params"),
        (OWNER, {"story": "yes"}, "invalid_params"), (OWNER, {"opening": "  "}, "invalid_params"),
        (OWNER, {"opening": "x" * 16_001}, "invalid_params"), (OWNER, {"lore": "lore_1"}, "invalid_params"),
        (OWNER, {"lore": [1]}, "invalid_params"),
    ]:
        assert begin(chat, account, **facts) == reason, facts
    assert kept(db, chat) == {}
    assert begin(chat, **STORY) == begin(chat, **STORY) == STORY
    stored = kept(db, chat)
    for other in ({}, {**STORY, "story": False}, {**STORY, "opening": "Else."}, {**STORY, "lore": []}):
        assert begin(chat, **other) == "chat_has_begun", other
    db.messages.append(chat, NewMessage(role="user", content="hi"))
    assert begin(chat, **STORY) == STORY  # a lost answer, asked for again after the first message
    assert begin(chat, OTHER, **STORY) == "conversation_owner_changed"
    assert kept(db, chat) == stored


def test_a_chat_a_person_wrote_in_takes_none(placed_agent, db):  # noqa: F811
    def said(**row):
        return lambda chat: db.messages.append(chat, NewMessage(**{"role": "user", "content": "hi", **row}))

    def undone(chat):
        said()(chat)
        session_db_execute_write(db, lambda conn: conn.execute("UPDATE messages SET active=0 WHERE session_id=?", (chat,)))

    def sent_to_the_first(chat):  # /new: the chat's messages wait under the id of the one before it
        first = create(placed_agent, "first")
        session_db_execute_write(db, lambda conn: conn.execute("UPDATE sessions SET chat_id=? WHERE id=?", (first, chat)))
        sent(db, first)

    def waits(status="queued", **payload):
        return lambda chat: sent(db, chat, status, **payload)

    machines = ("hidden", "internal_notification", "process_complete", "async_delegation_complete", "plugin_card",
                "model_switch", "personality_switch", "auto_continue")
    written = (said(), undone, said(display_kind="steer"), said(display_kind="content_refused"),
               said(display_kind="a_kind_of_tomorrow"), waits(), waits("started"), waits("unknown"), sent_to_the_first,
               waits(display_v1={"title_preview": "hi"}))
    for at, wrote in enumerate(written):
        chat = create(placed_agent, "wrote")
        wrote(chat)
        assert begin(chat, **STORY) == "chat_has_begun" and kept(db, chat) == {}, at
    alone = create(placed_agent, "alone")  # all of it from machines: together it is still no person's
    for wrote in (said(role="assistant"), *(said(display_kind=kind) for kind in machines),
                  waits(display_v1={"kind": "hidden"}), waits(local_automation_v1={"owner": "x"}),
                  waits(native_text_v1={"automation": {"owner": "x"}})):
        wrote(alone)
    assert begin(alone, **STORY) == STORY and kept(db, alone)


def test_two_at_once_and_a_message_in_between(placed_agent, db, monkeypatch):  # noqa: F811
    chat, late = create(placed_agent, "race"), create(placed_agent, "late")
    with ThreadPoolExecutor(2) as both:
        answers = list(both.map(lambda text: begin(chat, opening=text), ("One", "Two")))
    won = next(answer for answer in answers if answer != "chat_has_begun")
    assert answers.count("chat_has_begun") == 1 and kept(db, chat)["begins"]["opening"] == won["opening"]

    write = chat_beginning.session_db_execute_write

    def a_message_first(store, save):  # it arrives after every check made before the save
        db.messages.append(late, NewMessage(role="user", content="hi"))
        return write(store, save)

    monkeypatch.setattr(chat_beginning, "session_db_execute_write", a_message_first)
    assert begin(late, **STORY) == "chat_has_begun" and kept(db, late) == {}


def test_a_story_stays_one_in_every_chat_that_goes_on_from_it(placed_agent, chat, db):  # noqa: F811
    from types import SimpleNamespace

    from agent_runtime.chat_binding import stamp_chat_owner

    plain = create(placed_agent, "plain")
    begin(chat, **STORY), begin(plain, opening="Hello.")

    def goes_on(origin, mark):
        name = f"local-{mark}-{origin[-6:]}"
        db.sessions.create(NewSession(session_id=name, source="gui", parent_session_id=origin, model_config={mark: origin}))
        return name

    for origin, story in ((chat, True), (plain, None)):
        marks = ("_branched_from", "_delegate_from", "_reset_from", "_compressed_from")
        after = {mark: goes_on(origin, mark) for mark in marks}
        for mark, name in after.items():
            assert row_metadata(owner_row(db, name)).get("story") is story, mark
        for mark in ("_branched_from", "_reset_from"):  # once stamped, a chat answers for itself
            stamp_chat_owner({"client_scope": OWNER}, session_id=after[mark], agent=(PERSONA, placed_agent["persona_instance_id"]))
            assert db.sessions.get(after[mark]).model_config.get("story") is story, mark
        # Compressed during a turn, its next row carries the account and is never asked where it comes from.
        agent = SimpleNamespace(_session_init_model_config={}, _persona_chat_root_session_id=origin, _session_db=db)
        assert child_model_config(agent).get("story") is story
        # /new after a story is no ordinary chat.
        assert begin(after["_reset_from"]) == ("chat_has_begun" if story else {"story": False, "opening": None, "lore": []})


def test_a_chat_that_cannot_say_it_is_a_story_is_never_answered_no(placed_agent, chat, db):  # noqa: F811
    plain = create(placed_agent, "plain")
    begin(chat, **STORY)
    for name, config in (("local-branch", {"_branched_from": chat}), ("local-helper", {"_delegate_from": "local-branch"}),
                         ("local-plain", {"_branched_from": plain}), ("local-new", {}),
                         ("local-orphan", {"_branched_from": "local-gone"}), ("bg_1", {}), ("local-odd", {"story": "no"})):
        db.sessions.create(NewSession(session_id=name, source="gui", model_config=config))
    db.sessions.create(NewSession(session_id="local-broken", source="gui"))
    session_db_execute_write(db, lambda conn: conn.execute("UPDATE sessions SET model_config='{' WHERE id='local-broken'"))
    assert [is_story(db, each) for each in (chat, "local-branch", "local-helper")] == [True] * 3
    assert [is_story(db, each) for each in (plain, "local-plain", "local-new", "never-saved")] == [False] * 4
    for unknown in ("local-orphan", "bg_1", "local-odd", "local-broken"):
        with pytest.raises(ValueError):
            is_story(db, unknown)
