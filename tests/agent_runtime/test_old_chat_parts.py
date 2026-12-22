"""An old chat the old engine compressed into several parts is one chat on the session authority, under its first part's
id, for its owner; one whose parts do not belong together is refused and left as it was."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent_runtime.chats import ChatNotAdopted, adopt_chat
from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 - fixture
from tests.agent_runtime.test_authority_compressed_chat import FACTS, _ask, _shown
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture
from tests.agent_runtime.test_device_chat_link import MINE, OTHER, _Link
from tests.agent_runtime.test_serve_gateway_lane import _store_root  # noqa: F401 - fixture

OLD = "agent_runtime_persona_chat"


def _parts(db, seat, name, *, source=OLD, **changed):  # noqa: F811
    """A chat of three parts as the old engine left one: the last begins with two replies joined into one; *changed*
    is other facts of a part, by its number."""

    from persistence.conversation.messages import NewMessage
    from tests.fixtures.storage_seed import seed_session

    root = f"persona_chat_{seat}_{name:012d}" if source == OLD else f"plain_{name}"
    ids, said = [root, f"part_{name}_2", f"part_{name}_3"], []
    for number, part in enumerate(ids, 1):
        config = {"client_scope": MINE, "persona_id": "neko", "persona_instance_id": seat, "mission_chat_root_id": root}
        fields = {"model_config": config if source == OLD else {}, **changed.get(f"part{number}", {})}
        seed_session(db, part, source, parent_session_id=ids[number - 2] if number > 1 else None, **fields)
        if number == 3:
            first, second = (row for row in said if row.role == "assistant")
            db.messages.append_batch(part, [NewMessage(
                role="assistant", content="reply 1\nreply 2", message_uid=first.message_uid, timestamp=first.timestamp,
                absorbed_message_uids=(second.message_uid,))])
        for role, text in (("user", f"part {number}"), ("assistant", f"reply {number}")):
            db.messages.append(part, NewMessage(role=role, content=text))
        said += db.messages.read_transcript(part)
        if number < 3:
            db.sessions.end(part, "compression")
    return ids


def _stored(home):
    from agent_runtime.upstream_doors import session_db_read_all
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        return [[tuple(row) for row in session_db_read_all(db, f"SELECT * FROM {table} ORDER BY 1", [])]
                for table in ("sessions", "messages", "state_meta WHERE key NOT LIKE 'gateway.admission.%'")]


@pytest.fixture
def switched(persona_turns, seat, monkeypatch):  # noqa: F811
    from gateway.owner_identity import host_owner_subject
    from persistence_assembly import open_persistence, profile_scope

    authority, _model, _persona = persona_turns
    head = Path(os.environ["HERMES_HOME"])
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    authority.identity = {"provider": "local", "user_id": host_owner_subject()}
    with (open_persistence(profile_scope(home=head)) as theirs,
          open_persistence(profile_scope(home=authority.home)) as own):
        yield {"head": theirs, "own": own}


@pytest.mark.timeout(180)  # a real gateway start and two turns
def test_an_old_chat_of_several_parts_is_one_chat_by_its_first_ones_id(persona_turns, seat, switched):  # noqa: F811
    authority, model, _persona = persona_turns
    phone, tablet = _Link(authority, MINE), _Link(authority, OTHER)
    for name, store in enumerate(switched.values(), 1):
        root, *later = _parts(store, seat, name)
        assert tablet.ask("session.resume", session_id=root) == "conversation_owner_changed"
        # MUTATION: adopt the newest part alone, as upstream does, and the chat answers by that one's id.
        opened = _ask(authority, "session.resume", session_id=root)
        assert opened["session_id"] == root
        assert [text for _role, text, _sent in _shown(opened["messages"])] == [
            "part 1", "reply 1", "part 2", "reply 2", "part 3", "reply 3"]
        phone.ask("session.resume", session_id=root)
        model.script = [{"text": "going on"}]
        assert "going on" in json.dumps(phone.turn(root, text="go on"))  # by the first part's id, from a paired device
        assert "part 3" in json.dumps(model.requests[-1]["messages"])
        assert [line["session_id"] for line in _ask(authority, FACTS, session_id=root)["facts"]] == [root]
        assert _ask(authority, "session.resume", session_id=later[-1])["session_id"] == root
        listed = [row["session_id"] for row in phone.ask("session.list")["sessions"]]
        assert listed.count(root) == 1 and not set(listed) & set(later)
        assert tablet.ask("prompt.submit", session_id=root, text="x", submission_id="s") == "conversation_owner_changed"


@pytest.mark.timeout(180)  # a real gateway start
def test_an_old_chat_that_is_not_one_is_refused_and_left_as_it_was(persona_turns, seat, switched):  # noqa: F811
    from tests.fixtures.storage_seed import seed_session

    authority, _model, _persona = persona_turns
    phone, own = _Link(authority, MINE), switched["own"]
    theirs = {"client_scope": OTHER, "persona_instance_id": seat}
    cases = {"another account's part": (_parts(own, seat, 1, part2={"model_config": theirs}), "conversation_owner_changed"),
             "another person's part": (_parts(own, seat, 2, part3={"user_id": "telegram:42"}), "conversation_owner_changed"),
             "a split": (_parts(own, seat, 3), "chat_diverged"),
             "a part that does not read": (_parts(own, seat, 4), "chat_unreadable")}
    from agent_runtime.upstream_doors import session_db_execute_write

    seed_session(own, "part_3_other", OLD, parent_session_id="part_3_2")
    session_db_execute_write(own, lambda conn: conn.execute(
        "UPDATE sessions SET model_config='{bad' WHERE id='part_4_2'"))
    before = _stored(authority.home)
    for name, (parts, reason) in cases.items():
        assert phone.ask("session.resume", session_id=parts[0]) == reason, name
        assert phone.ask("prompt.submit", session_id=parts[0], text="x", submission_id=name) == reason, name
    # MUTATION: leave out _require_one_chat's calls and the chats refused at the adoption are settled by then.
    assert _stored(authority.home) == before

    busy = _parts(own, seat, 5)
    session_db_execute_write(own, lambda conn: conn.execute(
        "INSERT INTO session_turn_leases VALUES(?,'another engine',0,9e9)", (busy[0],)))
    # MUTATION: leave require_idle out of bind_old_chat_parts and the chat opens beside the turn that runs in it.
    assert phone.ask("session.resume", session_id=busy[0]) == "runtime_coordination_required"


@pytest.mark.timeout(180)  # a real gateway start and two turns
def test_a_chat_the_older_engine_compressed_after_the_move(persona_turns, seat, switched):  # noqa: F811
    """A person went back to the older engine for a while."""
    from persistence.conversation.messages import NewMessage
    from tests.fixtures.storage_seed import seed_session

    authority, model, _persona = persona_turns
    phone, head = _Link(authority, MINE), switched["head"]

    def compressed_there(parts, new):
        head.sessions.reopen(parts[0])
        for part in parts:
            head.sessions.reopen(part)
            head.sessions.end(part, "compression")
        seed_session(head, new, OLD, parent_session_id=parts[-1], model_config=head.sessions.get(parts[0]).model_config)
        head.messages.append(new, NewMessage(role="user", content="said over there"))

    parts = _parts(head, seat, 1)
    phone.ask("session.resume", session_id=parts[0])
    compressed_there(parts, "part_1_4")
    opened = phone.ask("session.resume", session_id=parts[0])
    assert opened["session_id"] == parts[0] and "said over there" in json.dumps(opened["messages"])
    model.script = [{"text": "going on"}]
    assert "going on" in json.dumps(phone.turn(parts[0], text="go on"))

    # Both engines compressed this one: there is no one line of it any more.
    both = _parts(head, seat, 2)
    assert phone.ask("session.resume", session_id=both[0])["session_id"] == both[0]
    own = switched["own"]
    own.sessions.end(both[-1], "compression")
    seed_session(own, "part_2_own", OLD, parent_session_id=both[-1], model_config={})
    compressed_there(both, "part_2_4")
    before = _stored(Path(os.environ["HERMES_HOME"])), _stored(authority.home)
    with pytest.raises(ChatNotAdopted, match="chat_diverged"):
        adopt_chat(authority.home, both[0])
    assert before == (_stored(Path(os.environ["HERMES_HOME"])), _stored(authority.home))


@pytest.mark.timeout(180)  # a real gateway start
def test_a_plain_old_chat_goes_upstreams_way(persona_turns, seat, switched):  # noqa: F811
    authority, _model, _persona = persona_turns
    parts = _parts(switched["own"], seat, 1, source="cli")
    assert _ask(authority, "session.resume", session_id=parts[0])["session_id"] == parts[-1]
