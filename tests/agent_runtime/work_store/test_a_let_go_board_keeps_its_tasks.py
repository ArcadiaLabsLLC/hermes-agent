"""A board that is let go of lists what it listed while it was shared. Real git; the git host is a stand-in."""

from __future__ import annotations

import logging
import subprocess

import pytest

from agent_runtime.realm_kit import RealmRevokedReason
from agent_runtime.realms import make_realm_local
from agent_runtime.store import RealmStore
from agent_runtime.work import board, default_brain, default_brain_dir
from agent_runtime.work import sync as work_sync
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _move
from tests.agent_runtime.work_store.test_board_of_a_moved_workspace import _write
from tests.agent_runtime.work_store.test_default_brain import (  # noqa: F401 - host is a fixture
    QUEUE_NOTE_PATH, _become_a_second_machine, _commit_row, _connected_realm, _git, host)
from work_store_support import LATER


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

    if way == "left":
        assert make_realm_local(realm.id, RealmRevokedReason.MEMBERSHIP_LEFT)[1]
    else:
        mine = RealmStore().create(name="Mine")
        assert _move(workspace_id=workspace, realm_id=mine.id, confirm_leave_realm=realm.id)["result"]["moved"]
    assert _git(root, "remote").strip() == "" and _write(workspace, "WORK-AFTERA") is False
    assert _listed(workspace) == ["WORK-AFTERA", *(["WORK-MYSENT", "WORK-THEIRS"] if checkout != "never read" else [])]
    assert ("WORK-UNSENA" in _git(root, "show", f"main:{QUEUE_NOTE_PATH}")) is (checkout == "unsent")
    assert ('"tasks_incomplete": true' in caplog.text) is (checkout == "never read")
    assert "WORK-AFTERA" not in _git(team, "show", f"main:{QUEUE_NOTE_PATH}")
