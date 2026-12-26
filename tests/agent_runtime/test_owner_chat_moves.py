"""A chat made, renamed, archived or deleted on the session owner reaches every window's list, as one the serve changed
does, and no agent goes on naming a deleted one. A real sessions-only gateway; the notices are read off the event log."""

from __future__ import annotations

import dataclasses
import uuid

import pytest

from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, chat  # noqa: F401  (fixture)
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_chat_list_moves_push import _Watcher

pytestmark = pytest.mark.timeout(90)


def test_a_chat_changed_on_the_session_owner_is_told_to_its_accounts_windows(persona_turns, chat, monkeypatch):  # noqa: F811
    """Mutations: do not wrap ``write_mutation`` and nothing but the replies is heard; announce with no account and the
    other one hears it."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import CHAT_MOVED_EVENT
    from agent_runtime.chat_binding import chat_list_moves
    from agent_runtime.serve import release_all
    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event
    from hermes_time import now

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    store = PersonaInstanceStore()
    mine, stranger = _Watcher("mine", MINE), _Watcher("stranger", OTHER)

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, client_scope=MINE,
                  persona_instance_id=chat["persona_instance_id"])

    async def mutate(operation, payload):
        rpc, _ = await authority.client()
        now = await rpc("session.resume", session_id=sid)
        await rpc("session.mutate", session_id=sid, request_id=uuid.uuid4().hex, operation=operation, payload=payload,
                  expected_revision=now["revision"], expected_generation=now["execution_generation"])

    try:
        model.script = [{"text": "hello"}]
        sid = authority.turn("hi", before=stamp).session_id
        assert mine.wait_for(1, created=True) == [(sid, "created")]
        # MUTATION: look for the chat only where its id says and the list never hears that it works.
        assert mine.wait_for(2) == [(sid, "turn_started"), (sid, "turn_ended")]
        for operation, payload in (("rename", {"title": "Release review"}), ("archive", {"archived": True}),
                                   ("archive", {"archived": False}), ("sidebar", {"pinned": True})):
            authority.run(mutate(operation, payload))
        looked, look = [], chat_list_moves.listed_chat_owner
        monkeypatch.setattr("agent_runtime.chat_binding.listed_chat_owner", lambda root: looked.append(root) or look(root))
        for text in ("again", "and again"):
            assert authority.turn(text, session_id=sid).outcome == "completed"
        assert mine.wait_for(9)[5:] == [(sid, "turn_started"), (sid, "turn_ended")] * 2
        assert looked == [sid]  # among many agents a look takes a third of a second
        EventLog().append(Event(type=CHAT_MOVED_EVENT, task_id=None, run_id=None, persona_id="neko", ts=now(),
                                payload={"session_id": sid}))
        assert authority.turn("once more", session_id=sid).outcome == "completed"
        mine.wait_for(11)
        assert looked == [sid, sid]
        # MUTATION: clear only the agent the chat's id names and the other one goes on naming a chat that is gone.
        named = [chat["persona_instance_id"], "personainst_drifted"]
        store.write(dataclasses.replace(store.get(named[0]), id=named[1]))
        for agent in named:
            store.patch_fields(agent, default_chat_session_id=sid)
        authority.run(mutate("delete", {}))
        assert mine.wait_for(12)[-1] == (sid, "deleted")
        assert mine.moves()[2:5] == [(sid, "renamed"), (sid, "archived"), (sid, "unarchived")]
        assert [store.get(agent).default_chat_session_id for agent in named] == [None, None]
        assert stranger.moves() == stranger.moves(created=True) == []
    finally:
        release_all("mine")
        release_all("stranger")


def _working(folder, project):
    """A chat's folder as an agent leaves it: files, git's read-only ones, and links out of it."""
    import os

    (folder / "notes" / ".git").mkdir(parents=True)
    (folder / "notes" / "draft.md").write_text("made here", encoding="utf-8")
    (folder / "notes" / ".git" / "object").write_text("x", encoding="utf-8")
    os.chmod(folder / "notes" / ".git" / "object", 0o444)
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(project), str(folder / "project"))
    else:
        (folder / "project").symlink_to(project, target_is_directory=True)
        (folder / "one.md").symlink_to(project / "mine.md")
        (project / "mine.md").chmod(0o444)
        (folder / "notes" / ".git" / "one.md").symlink_to(project / "mine.md")
        (folder / "notes" / ".git").chmod(0o555)
    return folder


def test_a_deleted_chats_own_folder_goes_when_the_client_says_so(persona_turns, chat, tmp_path):  # noqa: F811
    """The person was asked. A client that says nothing keeps the files; a refused delete does as well; the project a link
    leads to is never touched. Mutation: ignore what the client said and the first chat loses its files."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_turn import chat_folder
    from agent_runtime.chat_turn.locations import former_chat_folder

    authority, model, _persona = persona_turns
    project = tmp_path / "project"
    project.mkdir()
    (project / "mine.md").write_text("a person's", encoding="utf-8")

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, client_scope=MINE,
                  persona_instance_id=chat["persona_instance_id"])

    async def delete(session_id, payload, revision=None):
        rpc, _ = await authority.client()
        now = await rpc("session.resume", session_id=session_id)
        return await rpc("session.mutate", session_id=session_id, request_id=uuid.uuid4().hex, operation="delete",
                         payload=payload, expected_generation=now["execution_generation"],
                         expected_revision=now["revision"] if revision is None else revision)

    def new():
        model.script = [{"text": "hello"}]
        session_id = authority.turn("hi", before=stamp).session_id
        return session_id, _working(chat_folder(session_id), project)

    kept, folder = new()
    assert "chat_files" not in authority.run(delete(kept, {}))
    assert (folder / "notes" / "draft.md").is_file()

    asked, folder = new()
    before_the_short_names = _working(former_chat_folder("personainst_drifted", asked), project)
    another = _working(former_chat_folder("personainst_drifted", kept), project)
    # MUTATION: delete the folder before the write and these refused deletes lose the files.
    for payload, revision in (({"chat_files": "delete"}, 0), ({"chat_files": "all"}, None)):
        with pytest.raises(Exception):  # noqa: B017 - the wire's own error
            authority.run(delete(asked, payload, revision))
        assert (folder / "notes" / "draft.md").is_file()
    # The agent of the chat is gone: its chat is still the person's to delete.
    PersonaInstanceStore().retire(chat["persona_instance_id"], reason="removed")
    assert chat["persona_instance_id"] not in {copy.id for copy in PersonaInstanceStore().scan_all().instances}
    async def readable():
        rpc, _ = await authority.client()
        return await rpc("plugin.eternia-harness.chat_owner.readable", session_ids=[asked], client_scope=MINE)

    assert authority.run(readable())["session_ids"] == [asked]  # what Eternia asks before it deletes
    assert authority.run(delete(asked, {"chat_files": "delete"}))["chat_files"] == "deleted"
    assert not folder.exists() and not before_the_short_names.exists()
    assert (another / "notes" / "draft.md").is_file()
    assert (project / "mine.md").read_text(encoding="utf-8") == "a person's"
    import os

    if os.name != "nt":  # a second try on what is read-only changes the mode of no link's target
        assert (project / "mine.md").stat().st_mode & 0o777 == 0o444


def _started_again(until):
    """The owner's start: its part is put on a fresh ``write_mutation``."""
    import time

    from agent_runtime.chat_binding import tell_chat_moves
    from gateway import session_mutations

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(session_mutations, "write_mutation", session_mutations.write_mutation.__wrapped__)
        tell_chat_moves()
        end = time.monotonic() + 10
        while not until() and time.monotonic() < end:
            time.sleep(0.02)


def test_an_owner_stopped_after_a_delete_finishes_it_at_its_next_start(persona_turns, chat, monkeypatch):  # noqa: F811
    from agent_runtime import chat_turn
    from agent_runtime.chat_turn import chat_folder, noted_chats

    authority, model, _persona = persona_turns
    model.script = [{"text": "hello"}]

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, client_scope=MINE,
                  persona_instance_id=chat["persona_instance_id"])

    async def delete(session_id):
        rpc, _ = await authority.client()
        now = await rpc("session.resume", session_id=session_id)
        await rpc("session.mutate", session_id=session_id, request_id=uuid.uuid4().hex, operation="delete",
                  payload={"chat_files": "delete"}, expected_generation=now["execution_generation"],
                  expected_revision=now["revision"])

    def stopped(_session_id):
        raise RuntimeError("the owner stopped here")

    gone = authority.turn("hi", before=stamp).session_id
    folder = chat_folder(gone)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "draft.md").write_text("made here", encoding="utf-8")
    with monkeypatch.context() as patched:
        patched.setattr(chat_turn, "delete_chat_files", stopped)
        with pytest.raises(Exception):  # noqa: B017 - the wire's own error
            authority.run(delete(gone))
    assert (folder / "draft.md").is_file() and noted_chats() == [gone]
    _started_again(lambda: not noted_chats())
    assert not folder.exists() and noted_chats() == []


@pytest.mark.parametrize("answer, left", [(None, []), ("session_db_unavailable", ["mine"])])
def test_files_noted_for_a_chat_that_may_still_be_there_stay(monkeypatch, answer, left):
    """Stopped before the delete was written, or a store that does not open: the files are not touched."""
    import contextlib

    from agent_runtime import chats
    from agent_runtime.chat_binding.owner_chat_moves import _delete_noted
    from agent_runtime.chat_turn import chat_folder, files_go_with, noted_chats

    def open_chat(_session_id):
        if answer:
            raise chats.ChatNotFound(answer)
        return contextlib.nullcontext()

    folder = chat_folder("mine")
    folder.mkdir(parents=True)
    files_go_with("mine")
    monkeypatch.setattr(chats, "open_chat", open_chat)
    _delete_noted(noted_chats())
    assert folder.is_dir() and noted_chats() == left
