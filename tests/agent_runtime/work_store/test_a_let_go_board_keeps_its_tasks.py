"""A board that is let go of lists what it listed while it was shared. Real git; the git host is a stand-in."""

from __future__ import annotations

import logging
import shutil
import subprocess
from datetime import UTC, datetime

import pytest

from agent_runtime.install_roots import ensure_install_identity, roots
from agent_runtime.office import office_surface_path
from agent_runtime.realm_kit import RealmRevokedReason
from agent_runtime.realm_rekey.realm_rekey import rekey_realm
from agent_runtime.realms import make_realm_local
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.store.locations import workspace_path
from agent_runtime.vocabulary import STDIO_OWNER, now_iso
from agent_runtime.work import WorkRefused, board, default_brain, default_brain_dir, service
from agent_runtime.work import sync as work_sync
from agent_runtime.work.boards.batch.lane_git import board_clone
from agent_runtime.work.boards.work_store import brain_promotion, brain_remote
from agent_runtime.workspace_admin.workspace_slot_declare import declare
from agent_runtime.workspaces import load_document, write_document
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _move
from tests.agent_runtime.work_store.test_board_of_a_moved_workspace import _write
from tests.agent_runtime.work_store.test_default_brain import (  # noqa: F401 - host is a fixture
    QUEUE_NOTE_PATH, _become_a_second_machine, _commit_row, _connected_realm, _git, host)
from tests.serve_authority import minted
from work_store_support import LATER, bind_here, slot_decl


def _listed(ws) -> list[str]:
    [found] = work_sync.synced(ws, stale_ok=True).boards
    return sorted(board.ids_in_brain(found))


@pytest.mark.parametrize(("computer", "way", "checkout"), [
    ("made it", "left", "plain"), ("made it", "moved out", "unsent"), ("joined it", "left", "unsent"),
    ("joined it", "moved out", "plain"), ("made it", "left", "never read")])
def test_a_let_go_board_lists_what_it_listed(workspace, host, tmp_path, caplog, computer, way, checkout):
    """A task sent from this computer and one a teammate sent stay on the board, and the next one joins them. A commit
    of the person's own that was never sent stays where they made it. A last shared state git cannot read: the board
    lets go all the same and says that its list may be short."""
    caplog.set_level(logging.INFO, logger="agent_runtime.observability.receipts")
    realm, _url, team = _connected_realm(workspace, host)
    if computer == "joined it":
        _become_a_second_machine(workspace, tmp_path)
        default_brain.ensure_default_brain(workspace, issued_at=LATER)
    root = default_brain_dir(workspace)
    if checkout == "unsent":
        _commit_row(root, "WORK-UNSENA", push=False)
    assert _write(workspace, "WORK-MYSENT")
    teammate = tmp_path / "teammate"
    subprocess.run(["git", "clone", "-q", str(team), str(teammate)], check=True, capture_output=True)
    _commit_row(teammate, "WORK-THEIRS", push=True)
    assert _listed(workspace) == ["WORK-MYSENT", "WORK-THEIRS"]
    if checkout == "never read":
        _git(root, "update-ref", "-d", "refs/remotes/origin/main")

    _out(workspace, realm, way)
    assert _git(root, "remote").strip() == "" and _write(workspace, "WORK-AFTERA") is False
    assert _listed(workspace) == ["WORK-AFTERA", *(["WORK-MYSENT", "WORK-THEIRS"] if checkout != "never read" else [])]
    assert ("WORK-UNSENA" in _git(root, "show", f"main:{QUEUE_NOTE_PATH}")) is (checkout == "unsent")
    assert ('"tasks_incomplete": true' in caplog.text) is (checkout == "never read")
    assert ("may_be_short" in service._brain_state(workspace, observe=True)) is (checkout == "never read")
    assert "WORK-AFTERA" not in _git(team, "show", f"main:{QUEUE_NOTE_PATH}")


def test_the_shared_board_is_joined_by_a_press_that_names_what_goes(workspace, host, tmp_path):
    """Let in again: the board says which shared one it can join and which task would go there, and stays here until a
    press names it. A press that names none, or that a task written since is missing from, sends nothing; one that
    fails says why and may be made again at once. Another computer has none to name."""
    _realm, url, team = _connected_realm(workspace, host)
    _write(workspace, "WORK-MYSENT")
    brain_remote.detach_left_remote(workspace, at=LATER, server_id="srv_team")
    _write(workspace, "WORK-SINCEA")
    install = ensure_install_identity(roots.store_root()).install_id
    office_surface_path(workspace).parent.mkdir(parents=True, exist_ok=True)
    office_surface_path(workspace).write_text("{}", encoding="utf-8")

    def ask(operation, **fields):
        request = {} if operation == "capabilities" else {
            "install_id": install, "owner": service.WorkScope(install, workspace).owner, "request_id": "press"}
        return service.work_request(operation, {**request, **fields},
                                    minted(f"runtime.work.{operation}", caller=STDIO_OWNER))

    def state(**fields):
        return ask("capabilities", **fields)["default_brain"][workspace]

    assert "can_join" not in state()
    brain_remote.let_in_again(workspace, granted_at=datetime.now(UTC), server_id="srv_team")
    name, tip = url.rsplit("/", 1)[-1].removesuffix(".git"), _git(team, "rev-parse", "main")
    assert state(observe=True)["can_join"] == {"repo_name": name}
    named = state()["can_join"]
    assert named == {"repo_name": name, "tasks": [{"id": "WORK-SINCEA", "title": "written here"}]}
    for press in ({}, {"promote": True}, {"join": []}):
        with pytest.raises(WorkRefused, match="WORK-SINCEA"):
            ask("create_brain", **press)
    away = team.with_name("away")
    team.rename(away)
    with pytest.raises(WorkRefused):
        ask("create_brain", join=["WORK-SINCEA"])
    away.rename(team)
    assert _git(team, "rev-parse", "main") == tip and "can_join" in state()
    ask("create_brain", join=["WORK-SINCEA"])
    assert state() == {"state": "remote", "clone_url": url}
    assert "WORK-SINCEA" in _git(team, "show", f"main:{QUEUE_NOTE_PATH}")
    _become_a_second_machine(workspace, tmp_path)
    assert state() == {"state": "missing", "can_join": {"repo_name": name, "tasks": []}}
    ask("create_brain")
    assert state() == {"state": "remote", "clone_url": url}


def _out(ws, realm, way) -> None:
    if way == "moved out":
        mine = RealmStore().create(name="Mine")
        assert _move(workspace_id=ws, realm_id=mine.id, confirm_leave_realm=realm.id)["result"]["moved"]
    else:
        make_realm_local(realm.id, RealmRevokedReason.MEMBERSHIP_LEFT)


def _as_an_older_build_left_it(ws, realm, way) -> None:
    """The workspace is out; its board's folder, record, slot and remote are as while it was shared."""
    root, record, document = default_brain_dir(ws), board.binding_path(ws), load_document(ws)
    kept, bound = record.read_bytes() if record.exists() else None, root.exists()
    if bound:
        shutil.copytree(root, root.with_name("kept"), symlinks=True)
    _out(ws, realm, way)
    if bound:
        shutil.rmtree(root)
        root.with_name("kept").rename(root)
        bind_here(ws, brain=root)
    record.unlink(missing_ok=True)
    if kept is not None:
        record.write_bytes(kept)
    write_document(ws, document)


@pytest.mark.parametrize(("computer", "way", "first"), [
    ("made it", "moved out", "write"), ("joined it", "left", "write"), ("joined it", "moved out", "landing"),
    ("made it", "moved out", "declared again"), ("joined it", "left", "declared again"),
    ("never opened it", "left", "press"), ("joined it", "moved out", "unreadable")])
def test_a_board_an_older_build_left_connected(workspace, host, tmp_path, computer, way, first):
    """The first thing that would send or join lets go: what the board listed stays, the new task is this computer's
    own, whatever was declared for the workspace since. A workspace record that cannot be read sends nothing."""
    realm, _url, team = _connected_realm(workspace, host)
    assert _write(workspace, "WORK-MYSENT")
    if computer != "made it":
        _become_a_second_machine(workspace, tmp_path)
        if computer == "joined it":
            default_brain.ensure_default_brain(workspace, issued_at=LATER)
    _as_an_older_build_left_it(workspace, realm, way)
    tip = _git(team, "rev-parse", "main")
    if first == "press":
        default_brain.ensure_default_brain(workspace, issued_at=now_iso())
    if first == "landing":
        assert board_clone(workspace, "brain").local
    if first == "declared again":
        repo = {key: value for key, value in load_document(workspace)["slots"]["brain"]["repo"].items() if value}
        declare(workspace, [{"name": "brain", "repo": repo}, slot_decl("code")], issued_at=now_iso(), machine="m")
    if first == "unreadable":
        workspace_path(workspace).write_text("{broken", encoding="utf-8")
        with pytest.raises(WorkRefused, match="own record cannot be read"):
            _write(workspace, "WORK-AFTERA")
    else:
        assert _write(workspace, "WORK-AFTERA") is False
        assert _git(default_brain_dir(workspace), "remote").strip() == ""
        assert "brain" not in load_document(workspace)["slots"]
        listed = sorted(board.ids_in_brain(next(b for b in work_sync.synced(workspace).boards if b.slot == "brain")))
        assert listed == ["WORK-AFTERA", *(["WORK-MYSENT"] if computer != "never opened it" else [])]
    assert _git(team, "rev-parse", "main") == tip


@pytest.mark.parametrize("case", ["no server", "into a team", "came back", "connected on purpose"])
def test_a_board_that_goes_on_sending(workspace, host, tmp_path, case):
    realm, _url, team = _connected_realm(workspace, host)
    if case in ("no server", "into a team"):
        realm.server_id = None
        RealmStore().save(realm)
        target = RealmStore().create(name="Next", server_id="srv_team" if case == "into a team" else None)
        assert _move(workspace_id=workspace, realm_id=target.id)["result"]["moved"]
    elif case == "came back":
        document = load_document(workspace)
        _out(workspace, realm, "left")
        rekey_realm(realm.id)
        RealmStore().create(name="Team", server_id="srv_team", realm_id=realm.id)
        WorkspaceStore().create(name="Work", realm_id=realm.id, workspace_id=workspace)
        write_document(workspace, document)
        default_brain.ensure_default_brain(workspace, issued_at=now_iso())
    else:
        _out(workspace, realm, "left")
        brain_promotion.promote_default_brain(workspace, issued_at=now_iso())
        default_brain.ensure_default_brain(workspace, issued_at=now_iso())
        team = host.bare(host.created[-1])
        assert len(host.created) == 2
    assert _write(workspace, "WORK-SENTAA") is True
    assert "WORK-SENTAA" in _git(team, "show", f"main:{QUEUE_NOTE_PATH}")


@pytest.mark.parametrize("trouble", ["offline", "refused there"])
def test_a_write_that_could_not_be_sent_is_not_kept_waiting(workspace, host, trouble):
    """It is refused to whoever made it and is on no board, before and after the let-go; made again after it, it is
    on the board that stays."""
    realm, _url, team = _connected_realm(workspace, host)
    away = team.with_name("away")
    if trouble == "offline":
        team.rename(away)
    else:
        hook = team / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
    with pytest.raises(WorkRefused):
        _write(workspace, "WORK-NTSENT")
    assert _listed(workspace) == []
    _out(workspace, realm, "left")
    assert _listed(workspace) == []
    assert _write(workspace, "WORK-NTSENT") is False and _listed(workspace) == ["WORK-NTSENT"]
