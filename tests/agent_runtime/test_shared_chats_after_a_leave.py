"""A chat shared in a workspace of a server's realm, once the workspace is out of it: what is written then stays here.
Real git: a new clone of the shared repository says what arrived there."""

from __future__ import annotations

import threading

import pytest

from agent_runtime.prompt_observability import load_workspace_agents_context
from agent_runtime.realm_kit import RealmRevokedReason, read_realm_shared_from
from agent_runtime.realm_kit.rekey_journal import rekey_journal_path
from agent_runtime.realm_rekey.realm_rekey import rekey_realm
from agent_runtime.realms import make_realm_local
from agent_runtime.shared_chats import export_after_turn, shared_sessions_of
from agent_runtime.shared_chats import workspace_chat_export as export
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.store.locations import workspace_path
from agent_runtime.upstream_doors import transcript_rows
from agent_runtime.workspace_admin import show
from agent_runtime.workspace_admin.workspace_slot_declare import declare
from agent_runtime.workspaces import SlotRefused, bind, load_document, write_document
from persistence.conversation.messages import NewMessage
from tests.agent_runtime.test_workspace_chat_export import _lines, _published, chat, team  # noqa: F401 - fixtures
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _move

HELLO = "hello there"


@pytest.fixture
def shared(team, chat):
    """The workspace in a server's realm, its chat shared and sent once: ``(realm, say, arrived)``."""
    realm = RealmStore().create(name="Team", server_id="srv_team")
    item = WorkspaceStore().get(team["ws"])
    item.realm_id = realm.id
    WorkspaceStore().save(item)
    realm = RealmStore().get(realm.id)
    realm.workspace_ids = [item.id]
    RealmStore().save(realm)
    export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)
    looks = iter(range(99))

    def say(words):
        """One message, and what the end of its turn does."""
        chat.messages.append("chat_1", NewMessage(role="user", content=words))
        export_after_turn(chat, "chat_1", background=False)

    def arrived():
        lines = _lines(_published(team["remote"], team["tmp"], f"look-{next(looks)}"))
        return [(line["seq"], line["content"]) for line in lines]

    assert arrived() == [(1, HELLO)]
    return realm, say, arrived


@pytest.mark.parametrize("way", ["left", "moved out"])
def test_what_is_written_after_the_workspace_is_out_stays_here(shared, team, chat, way):
    realm, say, arrived = shared
    if way == "left":
        # The leave stops at another workspace's record: from that moment on nothing is sent.
        broken = workspace_path(WorkspaceStore().create(name="Elsewhere").id)
        good = broken.read_bytes()
        broken.write_text("{broken", encoding="utf-8")
        with pytest.raises(Exception):
            make_realm_local(realm.id, RealmRevokedReason.MEMBERSHIP_LEFT)
        say("while the leave waits")
        broken.write_bytes(good)
        make_realm_local(realm.id, RealmRevokedReason.MEMBERSHIP_LEFT)
        assert read_realm_shared_from(realm.id)["chats_unshared"] == 1
    else:
        mine = RealmStore().create(name="Mine")
        moved = _move(workspace_id=team["ws"], realm_id=mine.id, confirm_leave_realm=realm.id)["result"]
        assert moved["chats_unshared"] == 1
    say("afterwards")
    assert arrived() == [(1, HELLO)] and shared_sessions_of(team["ws"]) == []
    kept = [row["content"] for row in transcript_rows(chat, "chat_1")]
    assert kept == [HELLO, *(["while the leave waits"] if way == "left" else []), "afterwards"]
    with pytest.raises(SlotRefused, match="does not share its chats"):
        export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)


def test_a_chat_shared_again_after_the_return_goes_on_where_it_stopped(shared, team, chat):
    realm, say, arrived = shared
    mine = RealmStore().create(name="Mine")
    _move(workspace_id=team["ws"], realm_id=mine.id, confirm_leave_realm=realm.id)
    say("away")
    _move(workspace_id=team["ws"], realm_id=realm.id)
    say("back, not asked")
    assert arrived() == [(1, HELLO)]
    export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)
    say("shared again")
    assert arrived() == [(1, HELLO), (2, "away"), (3, "back, not asked"), (4, "shared again")]


def test_a_chat_stops_after_the_export_under_way(shared, team, chat):
    """The let-go waits for a write that holds the chats folder, and an export that waits behind the let-go sends
    nothing."""
    _realm, say, arrived = shared
    stop = threading.Thread(target=export.stop_sharing_chats, args=(team["ws"],), kwargs={"at": "2026-12-24T00:00:00Z"})
    held = export.chats_writer(team["ws"])[0]
    with held.admitted():
        stop.start()
        stop.join(0.4)
        assert stop.is_alive() and shared_sessions_of(team["ws"]) == ["chat_1"]
    stop.join(20)
    assert not stop.is_alive() and shared_sessions_of(team["ws"]) == []

    export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)
    chat.messages.append("chat_1", NewMessage(role="user", content="a turn that ends now"))
    with held.admitted():
        turn = export_after_turn(chat, "chat_1")
        turn.join(0.4)
        assert turn.is_alive()
        export.stop_sharing_chats(team["ws"], at="2026-12-24T00:00:00Z")
    turn.join(20)
    assert arrived() == [(1, HELLO)]


def test_a_chat_whose_project_alone_was_taken_out_is_sent_nowhere(shared, team):
    _realm, say, arrived = shared
    declare(team["ws"], [], issued_at="2026-10-30T10:00:00+00:00", machine="m")
    say("afterwards")
    assert arrived() == [(1, HELLO)]


def _stopped(ws):
    return show(ws, load=load_workspace_agents_context)["unshared_chats"]


@pytest.mark.parametrize("way", ["left", "came back after a leave", "moved out"])
def test_a_chat_an_older_build_left_shared_stops_at_its_next_turn(shared, team, chat, way):
    """What a build before the let-go left behind: the workspace is out, the chat's record still says shared. The end of
    the next turn sends nothing and the chat reads as no longer shared; shared again on purpose, it goes on."""
    realm, say, arrived = shared
    ws, record = team["ws"], export.home_of(team["ws"]).export_path("chat_1")
    kept, document = record.read_bytes(), load_document(ws)
    if way == "moved out":
        mine = RealmStore().create(name="Mine")
        _move(workspace_id=ws, realm_id=mine.id, confirm_leave_realm=realm.id)
    else:
        make_realm_local(realm.id, RealmRevokedReason.MEMBERSHIP_LEFT)
    if way == "left":
        rekey_journal_path(realm.id).unlink()  # the oldest builds owed no new ids
    if way == "came back after a leave":
        rekey_realm(realm.id)
        RealmStore().create(name="Team", server_id="srv_team", realm_id=realm.id)
        WorkspaceStore().create(name="Team", realm_id=realm.id, workspace_id=ws)
    write_document(ws, document)
    bind(ws, "launcher", str(team["tmp"] / "launcher"), issued_at="2026-10-29T10:00:00+00:00")
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_bytes(kept)

    assert shared_sessions_of(ws) == ["chat_1"]
    say("after the update")
    assert arrived() == [(1, HELLO)]
    assert (shared_sessions_of(ws), _stopped(ws)) == ([], ["chat_1"])
    export.share_workspace_chat(ws, "chat_1", True, session_db=chat)
    say("shared on purpose")
    assert [seq for seq, _ in arrived()] == [1, 2, 3] and _stopped(ws) == []


@pytest.mark.parametrize("server", [None, "srv_team"])
def test_a_chat_in_a_workspace_no_server_ever_held_goes_on(shared, team, server):
    """Moved into another own realm, and into a server's, its Project chosen by them."""
    realm, say, arrived = shared
    realm.server_id = None
    RealmStore().save(realm)
    assert _move(workspace_id=team["ws"], realm_id=RealmStore().create(name="Next", server_id=server).id)["result"]["moved"]
    say("afterwards")
    assert arrived() == [(1, HELLO), (2, "afterwards")]
