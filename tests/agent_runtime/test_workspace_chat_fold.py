"""The shared chat store per workspace, folded by turn (plan project-slots-and-shared-chats §6, row
RT-PROJECT-CHAT-SHARED-FOLD; the workspace absorbed Projects, RT-WS-ABSORB-RETIRE-PROJECT)."""

from __future__ import annotations

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

import json

from agent_runtime.chats import workspace_chat_store_path, workspace_chat_fold_path
from agent_runtime.chats import is_canonical_session_persistence
from agent_runtime.chats import (
    LEGACY_SHARED_SOURCE, LEGACY_UNIQUE_UID_INDEX, SHARED_SOURCE, UNIQUE_UID_INDEX, drop_chats, fold_shared_chat_folder,
    shared_store_reader)
from agent_runtime.store import WorkspaceStore
from agent_runtime.workspaces import set_category
from agent_runtime.workspaces import bind, declare

T0 = "2026-10-29T10:00:00+00:00"


def _line(uid, ts, seq, role, content, machine):
    return {"turn_uid": uid, "seq": seq, "role": role, "ts": ts, "content": content, "parent_turn_uid": None,
            "author": {"persona_instance_id": f"personainst_{machine}", "machine_id": machine, "namespace": "base"}}


def _write(folder, session, writer, *lines):
    path = folder / session / f"{writer}.base.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.writelines(json.dumps(line) + "\n" for line in lines)


def _messages(workspace_id, session):
    with shared_store_reader(workspace_id) as db:
        return [(row.message_uid, row.content) for row in db.messages.read_transcript(session)]


def _no_store(workspace_id):
    with shared_store_reader(workspace_id) as db:
        return db is None


def _team(name="Team", realm_id=None):
    return WorkspaceStore().create(name=name, realm_id=realm_id).id


def test_two_writers_of_one_chat_fold_into_one_session_in_turn_order(tmp_path):
    folder = tmp_path / "chats"
    _write(folder, "chat_1", "mach_a", _line("u1", 100.0, 1, "user", "a1", "mach_a"),
           _line("u3", 300.0, 2, "assistant", "a2", "mach_a"))
    _write(folder, "chat_1", "mach_b", _line("u2", 200.0, 1, "user", "b1", "mach_b"))
    ws = _team()
    result = fold_shared_chat_folder(ws, folder)
    assert result["inserted"] == 3 and result["sessions"] == ["chat_1"]
    assert _messages(ws, "chat_1") == [("u1", "a1"), ("u2", "b1"), ("u3", "a2")]
    with shared_store_reader(ws) as db:
        assert db.sessions.get("chat_1").source == SHARED_SOURCE
    # A turn appended later by one writer folds alone, after the others.
    _write(folder, "chat_1", "mach_b", _line("u4", 400.0, 2, "user", "b2", "mach_b"))
    assert fold_shared_chat_folder(ws, folder)["inserted"] == 1
    assert [uid for uid, _ in _messages(ws, "chat_1")] == ["u1", "u2", "u3", "u4"]


def test_a_refold_inserts_nothing_even_when_the_offsets_are_lost(tmp_path):
    folder = tmp_path / "chats"
    _write(folder, "chat_1", "mach_a", _line("u1", 100.0, 1, "user", "a1", "mach_a"))
    ws = _team()
    fold_shared_chat_folder(ws, folder)
    assert fold_shared_chat_folder(ws, folder)["inserted"] == 0
    workspace_chat_fold_path(ws).unlink()  # a re-pull that rewrote the files: every line read again
    again = fold_shared_chat_folder(ws, folder)
    assert again["inserted"] == 0 and again["skipped"] == 1
    assert len(_messages(ws, "chat_1")) == 1


def test_the_shared_store_is_never_canonical_chat_persistence(tmp_path):
    from tests._downstream.state_db_scope import open_test_store

    ws = _team()
    fold_shared_chat_folder(ws, tmp_path)  # creates the store
    own = open_test_store(db_path=tmp_path / "state.db")
    try:
        with shared_store_reader(ws) as shared:
            assert shared is not None and is_canonical_session_persistence(shared) is False
        assert is_canonical_session_persistence(own) is True  # positive control: the real store is
    finally:
        own.close()


def test_unsharing_the_chats_drops_the_store_and_nothing_else(tmp_path):
    from tests._downstream.state_db_scope import open_test_store

    own_path = tmp_path / "own" / "state.db"
    own_path.parent.mkdir()
    own = open_test_store(db_path=own_path)
    own.sessions.create(NewSession(session_id="mine", source="harness"))
    own.messages.append("mine", NewMessage(role="user", content="my own chat"))
    own.close()
    before = own_path.read_bytes()
    ws, other = _team(), _team("Other")
    declare(ws, [{"name": "launcher", "repo": {"clone_url": "https://example.com/l.git"}}], issued_at=T0, machine="m")
    set_category(ws, "chats", slot="launcher", subpath=None, shared=True, issued_at=T0)
    fold_shared_chat_folder(ws, tmp_path)
    fold_shared_chat_folder(other, tmp_path)
    assert workspace_chat_store_path(ws).is_file()
    set_category(ws, "chats", slot="launcher", subpath=None, shared=False, issued_at="2026-10-29T11:00:00+00:00")
    assert not workspace_chat_store_path(ws).exists()
    assert not workspace_chat_fold_path(ws).exists()
    assert workspace_chat_store_path(other).is_file()
    assert own_path.read_bytes() == before
    assert drop_chats(ws, reason="again")["removed"] == []


def _git(*args, cwd):
    import subprocess

    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": str(cwd)})


def test_a_realm_pull_folds_a_peers_shared_turns_on_a_machine_that_sent_none(tmp_path):
    """RT-PROJECT-CHAT-FOLD-WITHOUT-SENDING: the pull's workspace_chat_fold applier fetches and folds.

    Positive control: before the applier runs, the reader machine's store holds nothing.
    """
    import types

    from agent_runtime.realms import PULL_APPLIERS
    from agent_runtime.realms.sync.realm_sync.pull import _pull_shared_chats
    from agent_runtime.store import RealmStore

    remote, peer, mine = tmp_path / "remote.git", tmp_path / "peer", tmp_path / "mine"
    _git("init", "-q", "--bare", "-b", "main", str(remote), cwd=tmp_path)
    _git("clone", "-q", str(remote), str(peer), cwd=tmp_path)
    _write(peer / ".eternia" / "chats", "chat_s", "peer-box", _line("u1", 100.0, 1, "user", "from the peer", "peer-box"))
    _git("add", ".", cwd=peer)
    _git("commit", "-q", "-m", "peer turn", cwd=peer)
    _git("push", "-q", "origin", "HEAD:main", cwd=peer)
    _git("clone", "-q", str(remote), str(mine), cwd=tmp_path)
    realm = RealmStore().create(name="Realm")
    ws = _team(realm_id=realm.id)
    _share(ws, mine, "https://example.com/l.git")
    assert _no_store(ws) or _messages(ws, "chat_s") == []
    run = types.SimpleNamespace(realm=realm, shared_chats=None)
    assert _pull_shared_chats(run) is False  # a fold changes no realm artifact
    assert run.shared_chats["folded"] == [{"workspace_id": ws, "inserted": 1, "stale": False}]
    assert _messages(ws, "chat_s") == [("u1", "from the peer")]
    assert "workspace_chat_fold" in [applier.name for applier in PULL_APPLIERS]


def _share(ws, checkout, clone_url):
    """Declare ``launcher`` on ``ws``, bind it to ``checkout`` and share its chats there."""

    declare(ws, [{"name": "launcher", "repo": {"clone_url": clone_url}}], issued_at=T0, machine="m")
    bind(ws, "launcher", str(checkout), issued_at=T0)
    set_category(ws, "chats", slot="launcher", subpath=None, shared=True, issued_at=T0)


def _shared_workspace_with_a_peer_turn(tmp_path, name, text, realm_id=None):
    """A workspace whose chats slot is a clone of a remote a peer already pushed one turn to; its id."""

    remote, peer, mine = (tmp_path / f"{name}.git", tmp_path / f"{name}-peer", tmp_path / f"{name}-mine")
    _git("init", "-q", "--bare", "-b", "main", str(remote), cwd=tmp_path)
    _git("clone", "-q", str(remote), str(peer), cwd=tmp_path)
    _write(peer / ".eternia" / "chats", "chat_s", "peer-box", _line("u1", 100.0, 1, "user", text, "peer-box"))
    _git("add", ".", cwd=peer)
    _git("commit", "-q", "-m", "peer turn", cwd=peer)
    _git("push", "-q", "origin", "HEAD:main", cwd=peer)
    _git("clone", "-q", str(remote), str(mine), cwd=tmp_path)
    ws = _team(name, realm_id)
    _share(ws, mine, f"https://example.com/{name}.git")
    return ws


def test_a_realmless_shared_workspace_folds_on_the_serve_tick_and_a_realm_held_one_is_left_to_the_pull(tmp_path):
    """RT-PROJECT-CHAT-FOLD-REALMLESS. Positive control: the realm-held workspace's turn IS there to fold."""

    from agent_runtime.chats import fold_from_remote, fold_realmless_workspaces, realmless_shared_homes
    from agent_runtime.store import RealmStore

    solo = _shared_workspace_with_a_peer_turn(tmp_path, "solo", "no realm")
    team = _shared_workspace_with_a_peer_turn(tmp_path, "team", "in a realm", RealmStore().create(name="Realm").id)
    assert [home.id for home in realmless_shared_homes()] == [solo]
    tick = fold_realmless_workspaces()
    assert tick["folded"] == [{"workspace_id": solo, "inserted": 1, "stale": False}]
    assert _messages(solo, "chat_s") == [("u1", "no realm")]
    assert _no_store(team)  # the realm pull's, not this tick's
    assert fold_from_remote(team)["inserted"] == 1  # the control: it was foldable all along


def test_the_realmless_tick_is_bounded_and_round_robin(tmp_path):
    from agent_runtime.chats import fold_realmless_workspaces

    first_ws, second_ws = sorted(_shared_workspace_with_a_peer_turn(tmp_path, name, name) for name in ("pa", "pb"))
    first = fold_realmless_workspaces(limit=1)
    assert [row["workspace_id"] for row in first["folded"]] == [first_ws] and first["deferred"] == [second_ws]
    second = fold_realmless_workspaces(limit=1, cursor=first["next_cursor"])
    assert [row["workspace_id"] for row in second["folded"]] == [second_ws] and second["next_cursor"] == 0
    assert len(_messages(second_ws, "chat_s")) == 1


def test_the_serve_starts_a_realmless_fold_ticker_that_folds(tmp_path):
    import threading
    import time

    from hermes_cli.harness_parts.serve.queued_turns import start_realmless_fold_ticker

    solo = _shared_workspace_with_a_peer_turn(tmp_path, "solo", "ticked")
    stop = threading.Event()
    thread = start_realmless_fold_ticker(stop_event=stop, interval_s=0.01)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not (
                not _no_store(solo) and _messages(solo, "chat_s")):
            time.sleep(0.02)
    finally:
        stop.set()
        thread.join(timeout=5)
    assert _messages(solo, "chat_s") == [("u1", "ticked")]


def _store_names(workspace_id):
    import sqlite3

    conn = sqlite3.connect(workspace_chat_store_path(workspace_id))
    try:
        sources = sorted({row[0] for row in conn.execute("SELECT source FROM sessions")})
        indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        return sources, {LEGACY_UNIQUE_UID_INDEX, UNIQUE_UID_INDEX} & indexes
    finally:
        conn.close()


def test_a_project_edition_store_is_migrated_in_place_on_its_next_writable_open(tmp_path):
    """RT-WS-ABSORB-PERSISTED-NAMES-MIGRATE: the old source and index are read and renamed, turns kept."""
    import sqlite3

    folder = tmp_path / "chats"
    _write(folder, "chat_1", "mach_a", _line("u1", 100.0, 1, "user", "a1", "mach_a"))
    ws = _team()
    assert fold_shared_chat_folder(ws, folder)["inserted"] == 1
    # Rewind the store to what a Project-edition fold left on disk.
    conn = sqlite3.connect(workspace_chat_store_path(ws))
    conn.execute("UPDATE sessions SET source = ?", (LEGACY_SHARED_SOURCE,))
    conn.execute(f"DROP INDEX {UNIQUE_UID_INDEX}")
    conn.execute(f"CREATE UNIQUE INDEX {LEGACY_UNIQUE_UID_INDEX} ON messages(message_uid)")
    conn.commit()
    conn.close()
    assert _store_names(ws) == ([LEGACY_SHARED_SOURCE], {LEGACY_UNIQUE_UID_INDEX})
    # A read-only open reads the old store as it is and migrates nothing.
    with shared_store_reader(ws) as db:
        assert db.sessions.get("chat_1").source == LEGACY_SHARED_SOURCE
    assert _store_names(ws) == ([LEGACY_SHARED_SOURCE], {LEGACY_UNIQUE_UID_INDEX})
    # The next fold (a writable open) migrates; the turn is held, a new one folds, a replay inserts nothing.
    _write(folder, "chat_2", "mach_b", _line("u2", 200.0, 1, "user", "b1", "mach_b"))
    assert fold_shared_chat_folder(ws, folder)["inserted"] == 1
    assert _store_names(ws) == ([SHARED_SOURCE], {UNIQUE_UID_INDEX})
    assert _messages(ws, "chat_1") == [("u1", "a1")]
    workspace_chat_fold_path(ws).unlink()  # every line read again: the new UNIQUE index holds
    again = fold_shared_chat_folder(ws, folder)
    assert again["inserted"] == 0 and again["skipped"] == 2
