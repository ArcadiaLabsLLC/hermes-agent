"""The task board of a workspace moved between a server's realm and another, through ``runtime.workspace.move_realm``.

Real git on disk; every member and computer has a store of its own (``_Team``), the git host is a stand-in.
"""

from __future__ import annotations

import pytest

from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync
from agent_runtime.shared_chats import workspace_chat_export as chat_export
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.work import OPERATOR, Op, RowOp, RowRef, board, default_brain, default_brain_dir, service
from agent_runtime.work import sync as work_sync
from agent_runtime.workspaces import declare_one_slot, load_document, workspace_slots, write_document
from tests.agent_runtime.test_workspace_move_leaves_every_realm import _own_realm
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _move, _Team
from tests.agent_runtime.work_store.test_default_brain import (  # noqa: F401 - host is a fixture
    QUEUE_NOTE_PATH, _git, _promoted, _record, host)
from work_store_support import ISSUED, LATER, slot_decl


@pytest.fixture
def team(tmp_path, monkeypatch):
    return _Team(tmp_path, monkeypatch)


def _boards(ws):
    return [(b.clone_url, b.bound_here) for b in board.workspace_boards(ws) if b.slot == "brain"]


def _write(ws, row_id) -> bool:
    [found] = [b for b in board.workspace_boards(ws) if b.slot == "brain"]
    raw = f"- **`{row_id}` — written here** · READY 2026-11-12"
    return work_sync.writer_for(found).apply(RowOp(RowRef("brain", QUEUE_NOTE_PATH, row_id), Op.APPEND, OPERATOR,
                                                    f"req-{row_id}", {"rows": [raw], "files": {}})).pushed


def test_a_move_out_disconnects_the_board(team, host, monkeypatch):
    """Alice moves a shared workspace into a realm of her own. Her tasks stay with her from before the move is saved,
    on her other computer too; the shared Project stays but takes no new task by itself; Carol's team keeps the board
    once Alice moves it back, and Alice's tasks go there only when she asks."""
    shared = team.found("alice", "Team Realm", "srv_team")
    mine = _own_realm(team, "alice", "Mine")
    ws = WorkspaceStore().create(name="Roadmap", realm_id=shared.id).id
    _promoted(ws)
    [url], root = [b.clone_url for b in board.workspace_boards(ws)], default_brain_dir(ws)
    shared_board = host.bare(host.created[0])
    declare_one_slot(ws, slot_decl("code"), issued_at=ISSUED, machine="m")
    document = load_document(ws)
    document["categories"] = {"boards": {"slot": "code", "subpath": ".eternia/boards", "shared": False,
                                         "issued_at": ISSUED, "revision": 1}}
    write_document(ws, document)
    publish_realm_sync(shared.id)
    publish_realm_sync(mine.id)
    team.join("laptop", shared)
    default_brain.ensure_default_brain(ws, issued_at=LATER)
    chat_export._write_cursor(chat_export.home_of(ws), "chat_1", {"session_id": "chat_1", "shared": True})
    _own_realm(team, "laptop", "Mine", mine.id)
    pull_realm_sync(mine.id)
    tip = _git(shared_board, "rev-parse", "main")

    def on_her_own():
        assert (_boards(ws), _write(ws, f"WORK-{team_member.upper()}")) == ([(None, True)], False)
        assert _git(shared_board, "rev-parse", "main") == tip
        assert "brain" not in load_document(ws)["slots"]
        assert [(b.slot, b.board_default) for b in board.workspace_boards(ws)] == [("code", False), ("brain", True)]

    team.be("alice")
    team_member = "alicea"
    with monkeypatch.context() as broken:
        broken.setattr(WorkspaceStore, "save", lambda *_a, **_k: (_ for _ in ()).throw(OSError("disk full")))
        assert "result" not in _move(workspace_id=ws, realm_id=mine.id, confirm_leave_realm=shared.id)
    assert WorkspaceStore().get(ws).realm_id == shared.id and _git(root, "remote").strip() == ""
    moved = _move(workspace_id=ws, realm_id=mine.id, confirm_leave_realm=shared.id)["result"]
    assert (moved["moved"], moved["board_disconnected"]) == (True, True)
    on_her_own()
    assert service._brain_state(ws, observe=False)["reason"] == "remote_offered"
    publish_realm_sync(shared.id)
    publish_realm_sync(mine.id)

    team.be("laptop")
    team_member = "laptop"
    pull_realm_sync(mine.id)
    on_her_own()
    assert chat_export.load_cursor(ws, "chat_1") is None  # the chat shared from this computer is shared no more

    team.be("alice")
    back = _move(workspace_id=ws, realm_id=shared.id)["result"]
    assert (back["moved"], back["board_disconnected"]) == (True, False)
    publish_realm_sync(shared.id)
    publish_realm_sync(mine.id)
    team.join("carol", shared)
    assert _boards(ws) == [(url, False)]
    assert load_document(ws)["categories"]["boards"]["slot"] == "code"
    assert default_brain.ensure_default_brain(ws, issued_at=LATER).clone_url == url and _write(ws, "WORK-CAROLA")
    team.be("alice")
    assert "WORK-ALICEA" not in _git(shared_board, "show", f"main:{QUEUE_NOTE_PATH}")
    default_brain.ensure_default_brain(ws, issued_at=LATER)
    assert _boards(ws) == [(url, True)]
    assert "WORK-ALICEA" in _git(shared_board, "show", f"main:{QUEUE_NOTE_PATH}")
    team.be("laptop")
    pull_realm_sync(mine.id)  # her own realm lets it go first
    pull_realm_sync(shared.id)
    default_brain.ensure_default_brain(ws, issued_at=LATER)
    assert _boards(ws) == [(url, True)] and _write(ws, "WORK-AGAINA")


def _may_not_publish(*_a, **_k):
    raise workspace_slots.SlotRefused(workspace_slots.REASON_REALM_PUBLISH_DENIED, "membership_denied")


@pytest.mark.parametrize("case", ["the same server", "never announced"])
def test_a_move_that_keeps_the_board_connected(team, host, monkeypatch, case):
    """A move inside one server's realms changes nothing, and neither does one out of it for a repository the person
    made and the realm was never told of."""
    shared = team.found("alice", "Team Realm", "srv_team")
    target = RealmStore().create(name="Next", server_id="srv_team" if case == "the same server" else None)
    ws = WorkspaceStore().create(name="Roadmap", realm_id=shared.id).id
    with monkeypatch.context() as limited:
        if case == "never announced":
            limited.setattr(workspace_slots, "require_publish_right", _may_not_publish)
        _promoted(ws)
    assert _record(ws)["declaration"]["state"] == ("declared" if case == "the same server" else "pending")
    before = _boards(ws)
    moved = _move(workspace_id=ws, realm_id=target.id, confirm_leave_realm=shared.id)["result"]
    assert (moved["moved"], moved["board_disconnected"]) == (True, False)
    assert _boards(ws) == before and before[0][0] and _write(ws, "WORK-SENTAA")
