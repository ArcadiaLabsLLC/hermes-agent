"""A shared task board whose workspace left the server's realm on a build that did not let go of it: let go of at the
next thing that would send to the shared repository or join it (a write, a landing, a press)."""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.realm_kit import departures
from agent_runtime.vocabulary import NotFound, run_git
from agent_runtime.work.boards.work_store.board import (
    DEFAULT_BRAIN_SLOT,
    PERSONAL_BOARD_ID,
    Board,
    default_board,
    let_go_of,
    read_binding,
)
from agent_runtime.work.boards.work_store.brain_remote import detach_left_remote, retire_left_slot
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.locations import default_brain_dir
from agent_runtime.workspaces import bound_path, live_slots, load_document, normalize_remote, stamp_epoch

__layer__ = "stores"
__all__ = ["board_to_write", "let_go_if_left"]


def board_to_write(board: Board) -> Board:
    """``board``, or the one that stays in its place on this machine when the workspace had left it."""

    if board.local or board.slot != DEFAULT_BRAIN_SLOT or not let_go_if_left(board.workspace_id):
        return board
    own = default_board(board.workspace_id)
    if own is None:
        raise WorkRefused(Reason.NO_BRAIN, board.slot)
    return own


def let_go_if_left(workspace_id: str) -> bool:
    """Before anything is sent to the workspace's shared repository or it is joined: a workspace that left the
    server's realm after its board was connected, on a build that did not let the board go then, lets go of it now
    (:func:`detach_left_remote`, :func:`retire_left_slot`). True when it did. A board connected after that, or in a
    workspace no server ever held, or back in a realm of that server, goes on."""

    if workspace_id == PERSONAL_BOARD_ID:
        return False
    record = read_binding(workspace_id)
    slot = live_slots(load_document(workspace_id)).get(DEFAULT_BRAIN_SLOT) or {}
    url = (slot.get("repo") or {}).get("clone_url") or (record or {}).get("remote_url")
    if not url or let_go_of(record, url):
        return False
    try:
        # MUTATION: count a return and test_a_board_an_older_build_left_connected's one that came back sends nothing.
        left = max((gone for gone in departures(workspace_id) if not gone.back), key=lambda gone: gone.at, default=None)
    except NotFound:  # a board of no workspace record (the default one) is in no realm
        return False
    except (OSError, ValueError) as unreadable:
        raise WorkRefused(Reason.UNAVAILABLE, "the workspace's own record cannot be read") from unreadable
    if left is None:
        return False
    since = _connected_at(workspace_id, record, slot, url)
    # MUTATION: leave the time out and the board connected on purpose after the leave stays here.
    if since is None or since >= left.at.timestamp():
        return False
    detach_left_remote(workspace_id, at=left.at.isoformat(), server_id=left.server_id, moved=left.moved)
    if not let_go_of(read_binding(workspace_id), url):
        return False
    retire_left_slot(workspace_id, server_id=left.server_id)
    return True


def _connected_at(workspace_id: str, record: dict[str, Any] | None, slot: dict[str, Any], url: str) -> float | None:
    """When this machine's board was connected to ``url``: when it made the repository, when the checkout it joined
    in first held it, or when the slot was declared, which any later declaring of the workspace's slots renews."""

    if record and record.get("remote_url") and normalize_remote(str(record["remote_url"])) == normalize_remote(url):
        # MUTATION: skip it and the board connected on purpose, in a checkout older than the leave, stays here.
        made = stamp_epoch(record.get("promoted_at"))
        if made is not None:
            return made
    times = [stamp_epoch(slot.get("declared_at"))]
    here = bound_path(DEFAULT_BRAIN_SLOT, workspace_id=workspace_id)
    if here is not None and here.parent == default_brain_dir(workspace_id).parent and here.is_dir():
        log = run_git(["log", "-g", "--format=%gd", "--date=unix", "HEAD"], repo=here, timeout=60)
        times += [float(at) for at in re.findall(r"@\{(\d+)", str(log.stdout))]
    return min((at for at in times if at is not None), default=None)
