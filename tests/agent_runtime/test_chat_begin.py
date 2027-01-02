"""What a chat begins with (``runtime.persona.chat.begin``): kept once however often it is sent, never on a chat a
person wrote in, never by another account, and a story stays one in every chat that goes on from it."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest

from agent.prompt_builder import steer_user_row
from agent_runtime.chat_history import newest_chat, read_persona_chat
from agent_runtime.chat_settings import chat_beginning
from agent_runtime.chats import child_model_config, is_story, owner_row, row_metadata
from agent_runtime.upstream_doors import session_db_execute_write, transcript_rows
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.placed_agent import OTHER, OWNER, PERSONA, chat_head, placed_agent, qa_persona, rpc  # noqa: F401  (fixtures)
from tests.agent_runtime.test_instance_history import create, read_history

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
               said(display_kind="a_kind_of_tomorrow"),
               said(content=steer_user_row("hi")["content"], display_kind="hidden"), waits(), waits("started"), waits("unknown"), sent_to_the_first,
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
            stored = db.sessions.get(after[mark]).model_config
            assert stored.get("story") is story, mark
            # A branch holds the same first messages; a chat begun with /new has none of them.
            assert bool(stored.get("begins")) is (mark == "_branched_from"), mark
        # Compressed during a turn, its next row carries the account and is never asked where it comes from.
        agent = SimpleNamespace(_session_init_model_config={}, _persona_chat_root_session_id=origin, _session_db=db)
        assert child_model_config(agent).get("story") is story
        # /new after a story is no ordinary chat.
        assert begin(after["_reset_from"]) == ("chat_has_begun" if story else {"story": False, "opening": None, "lore": []})


def test_a_chat_after_a_deleted_one_is_stamped_a_story(placed_agent, db):  # noqa: F811
    from agent_runtime.chat_binding import stamp_chat_owner

    agent = (PERSONA, placed_agent["persona_instance_id"])
    begin(story := create(placed_agent, "gone"), **STORY)
    plain = create(placed_agent, "plain")
    for name, origin, source in (("local-new1", story, "gui"), ("local-new2", "local-new1", "gui"), ("local-new3", plain, "gui"),
                                 ("20270102_app", story, "telegram")):
        db.sessions.create(NewSession(session_id=name, source=source, model_config={"_reset_from": origin}))
    assert db.sessions.delete(story, media_root="")
    for name, known in (("local-new2", True), ("local-new3", None), ("20270102_app", None)):
        stamp_chat_owner({"client_scope": OWNER}, session_id=name, agent=agent)
        assert db.sessions.get(name).model_config.get("story") is known, name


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
    assert [is_story(db, each) for each in (plain, "local-plain", "local-new", "never-saved", "local-orphan", "bg_1")] == [False] * 6
    for unknown in ("local-odd", "local-broken"):
        with pytest.raises(ValueError):
            is_story(db, unknown)


def test_an_opening_is_said_once_or_not_at_all(chat, db, monkeypatch):
    def said():
        rows = transcript_rows(db, chat)
        assert db.sessions.get(chat).message_count == len(rows)
        return [(row["role"], row["content"]) for row in rows]

    before = db.sessions.get(chat).as_session_row()["runtime_generation"]
    with monkeypatch.context() as patch:  # the computer stops between the two
        patch.setattr(chat_beginning.time, "time", lambda: 1 / 0)
        begin(chat, **STORY)
    assert said() == [] and kept(db, chat) == {}
    assert begin(chat, **STORY) == begin(chat, **STORY) == STORY  # an answer that was lost
    assert said() == [("assistant", STORY["opening"])]
    assert db.sessions.get(chat).as_session_row()["runtime_generation"] == before
    assert db.search.search_messages(query="tent", limit=5)[0].session_id == chat


def test_a_chat_with_an_opening_alone_is_in_no_list_until_somebody_writes(placed_agent, db):  # noqa: F811
    def listed():
        return {row["session_id"] for row in read_history(persona_instance_id=placed_agent["persona_instance_id"])["result"]["conversations"]}

    chats = {name: create(placed_agent, name) for name in ("alone", "picked", "wrote", "waits", "muted", "sent", "empty")}
    for name in ("alone", "picked", "wrote", "waits", "muted", "sent"):
        begin(chats[name], opening="Welcome back.")
    db.messages.append(chats["picked"], NewMessage(role="user", content="m", display_kind="model_switch"))
    db.messages.append(chats["wrote"], NewMessage(role="user", content="hi"))
    sent(db, chats["waits"])
    db.messages.append(chats["muted"], NewMessage(role="user", content=steer_user_row("hi")["content"], display_kind="hidden"))
    db.messages.append(chats["sent"], NewMessage(role="assistant", content="from hermes send"))
    only = create(placed_agent, "only")  # no opening is kept for it
    db.messages.append(only, NewMessage(role="assistant", content="from hermes send"))
    assert {chats["alone"], chats["picked"]} == {*chats.values(), only} - listed()
    assert read_persona_chat(chats["alone"], client_scope=OWNER)["session_id"] == chats["alone"]  # opened by its id


def test_a_story_never_is_its_agents_own_chat(placed_agent, db):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import bind_chat, make_current, move_chat_rpc
    from agent_runtime.chats import chat_in

    store, seat = PersonaInstanceStore(), placed_agent["persona_instance_id"]
    reader = SimpleNamespace(unbounded=False, scope=OWNER)
    plain, story = create(placed_agent, "plain"), create(placed_agent, "story")
    db.messages.append(plain, NewMessage(role="user", content="hi"))
    assert store.get(seat).default_chat_session_id == story
    begin(story, story=True)
    db.messages.append(story, NewMessage(role="user", content="hi"))
    assert store.get(seat).default_chat_session_id == plain  # its newest ordinary one
    another = create(placed_agent, "another")
    for own in (another, plain):
        if own == plain:
            bind_chat(store, persona_id=PERSONA, persona_instance_id=seat, session_id=own)
        make_current(chat_in(db, story), place=None)  # a person writes in it
        assert move_chat_rpc({"persona_instance_id": seat, "client_scope": OWNER}, session_id=story)["session_id"] == story  # opens it
        assert store.get(seat).default_chat_session_id == own
    assert newest_chat(reader, seat) in (plain, another)


def test_the_agent_leaves_before_the_facts_stand_and_is_put_back_when_they_are_refused(placed_agent, db, monkeypatch):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import bind_chat

    store, seat = PersonaInstanceStore(), placed_agent["persona_instance_id"]
    plain, story, write = create(placed_agent, "plain"), create(placed_agent, "story"), chat_beginning.session_db_execute_write

    def current():
        return store.get(seat).default_chat_session_id

    def begun_while(meanwhile):
        def first(at_db, save):
            assert current() == plain  # a stop here leaves an ordinary chat its agent has left
            meanwhile()
            return write(at_db, save)

        with monkeypatch.context() as patch:
            patch.setattr(chat_beginning, "session_db_execute_write", first)
            return begin(story, story=True)

    def somebody_writes():
        db.messages.append(story, NewMessage(role="user", content="hi"))

    def moves_on():
        bind_chat(store, persona_id=PERSONA, persona_instance_id=seat, session_id=another)
        store.patch_fields(seat, display_name="Renamed")
        somebody_writes()

    assert begun_while(lambda: bind_chat(store, persona_id=PERSONA, persona_instance_id=seat, session_id=story)) == {
        "story": True, "opening": None, "lore": []} and current() == plain  # opened once more just before
    story = create(placed_agent, "refused")
    assert begun_while(somebody_writes) == "chat_has_begun" and current() == story
    another, story = create(placed_agent, "another"), create(placed_agent, "moved on")
    plain = create(placed_agent, "newest")  # the ordinary one it goes back to
    bind_chat(store, persona_id=PERSONA, persona_instance_id=seat, session_id=story)
    assert begun_while(moves_on) == "chat_has_begun"
    assert current() == another and store.get(seat).display_name == "Renamed"


def test_a_story_that_waits_for_a_realm_holds_up_no_other_chat(placed_agent, db):  # noqa: F811
    import threading
    import time

    from agent_runtime.store import realm_write_lock

    plain, story = create(placed_agent, "plain"), create(placed_agent, "story")
    with ThreadPoolExecutor(1) as beside:
        held, release = threading.Event(), threading.Event()

        def pull():
            with realm_write_lock():
                held.set()
                release.wait(20)

        pulling = threading.Thread(target=pull)
        pulling.start()
        try:
            assert held.wait(10)
            begins = beside.submit(begin, story, story=True)
            time.sleep(0.5)  # by now it waits for the realm
            began = time.monotonic()
            db.messages.append(plain, NewMessage(role="user", content="hi"))
            assert time.monotonic() - began < 2 and not begins.done()
        finally:
            release.set()
            pulling.join()
        assert begins.result(20)["story"] is True
