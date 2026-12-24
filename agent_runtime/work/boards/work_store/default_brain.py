"""The default brain — a workspace whose repos carry no brain still has a todo board (plan §4).

``ensure_default_brain`` writes a two-note skeleton under ``default_brain_dir(ws)``, makes
it a git repository with one commit under hermes's own per-machine identity (``-c`` pairs, never
``git config``) and records a MACHINE-LOCAL binding, ``board.binding_path(ws)``
(``{slot, path, brain_dir, default_branch, created_at, machine, remote_url}``). It is
not a declared slot in the realm-synced slot document, so it works the same in every realm and
never needs the realm publish right (owner ruling 2026-10-18 on ``RT-WORK-DEFAULT-BRAIN-REALM``).
It starts local-only: no remote, nothing pushed.

It is the WORKSPACE's own brain and stays when a repo slot with a brain is bound (owner ruling 2026-11-02,
RT-WORK-WORKSPACE-BRAIN-KEPT, retiring the move into the first repo brain and its ``retire_binding``; a
``retired_into`` an older build wrote is no longer read).

A SECOND machine adopts the declared
slot instead of creating a brain: it clones the remote (``adopt_remote`` into an empty repo), binds
it. A machine that had already made its own LOCAL brain folds that brain's rows into the adopted one once,
in one commit with the IDs kept, and its binding then records the remote as declared
(``_fold_local_brain``, RT-WORK-ADOPTED-BRAIN-BESIDE-LOCAL).
Pinned by ``tests/agent_runtime/work_store/test_default_brain.py``.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from agent_runtime.work.locations import default_brain_dir
from agent_runtime.workspaces import bound_path, resolve_slot, stamp_epoch
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store.board import (
    DEFAULT_BRAIN_SLOT,
    Board,
    board_rows,
    declaration_state,
    declared_boards,
    default_board,
    has_brain_here,
    ids_in_brain,
    let_go_of,
    read_binding,
)
from agent_runtime.work.boards.work_store.brain_promotion import _append_rows
from agent_runtime.work.boards.work_store.brain_remote import PROMOTE_RETRY_S
from agent_runtime.work.boards.work_store.brain_skeleton import (
    QUEUE_DIR,
    _commit_skeleton,
    _write_binding,
    skeleton,
    this_machine,
)
from agent_runtime.work.boards.work_store.grammar import Row, parse_note
from agent_runtime.work.boards.work_store.left_board import let_go_if_left
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = [
    "ensure_default_brain",
]

def _declared_brain(workspace_id: str) -> dict[str, Any]:
    """The live ``brain`` declaration of the workspace's slot document."""

    resolved = resolve_slot(workspace_id, DEFAULT_BRAIN_SLOT)
    return resolved.declaration if resolved else {}


def _bind_declared_brain(workspace_id: str, path: str, issued_at: str) -> None:
    """Bind the declared ``brain`` on this machine (the workspace's slot fill)."""

    from agent_runtime.workspaces import bind

    bind(workspace_id, DEFAULT_BRAIN_SLOT, path, issued_at=issued_at)


def _settle_pending(workspace_id: str, record: dict[str, Any], issued_at: str) -> None:
    """A staged declaration the Launcher has since declared (same clone URL): bind it here, mark it declared."""

    declared = _declared_brain(workspace_id)
    url = (declared.get("repo") or {}).get("clone_url")
    if declaration_state(record) != "pending" or not url or url != record.get("remote_url"):
        return
    _bind_declared_brain(workspace_id, str(record["path"]), issued_at)
    _write_binding(workspace_id, {**record, "declaration": {"state": "declared"}})


def _adopt_declared_brain(workspace_id: str, root: Path, issued_at: str) -> Board | None:
    """A second machine: clone the declared ``brain`` slot's remote instead of creating a brain (None: not here)."""

    from agent_runtime.vocabulary import run_git
    from agent_runtime.realm_git import AdoptRefused, adopt_remote

    declared = _declared_brain(workspace_id)
    repo = declared.get("repo") or {}
    url, branch = repo.get("clone_url"), str(repo.get("default_branch") or "main")
    here = bound_path(DEFAULT_BRAIN_SLOT, workspace_id=workspace_id)
    record = read_binding(workspace_id) or {}
    # MUTATION: drop ``let_go_of`` and test_a_leave_keeps_new_work_here_and_a_second_call_finishes_it's press sends.
    if not url or (here is not None and here.is_dir()) or record.get("remote_url") == url or let_go_of(record, url):
        return None
    target = root if not (root / ".git").exists() else root.with_name("brain-remote")
    target.mkdir(parents=True, exist_ok=True)
    run_git(["init", "-q", "-b", branch], repo=target, timeout=60)
    try:
        adopt_remote(target, url, branch=branch)
    except AdoptRefused as refused:
        receipts.emit("work.brain_adopt_refused", workspace_id=workspace_id, reason=refused.reason)
        return None
    _bind_declared_brain(workspace_id, str(target), issued_at)
    receipts.emit("work.brain_adopted", workspace_id=workspace_id, url=url, path=target.name)
    return _fold_local_brain(workspace_id, issued_at) or _declared_brain_board(workspace_id, url)


def _declared_brain_board(workspace_id: str, url: str) -> Board | None:
    """The declared ``brain`` board over ``url``, bound here with its brain (None: not here)."""

    return next((board for board in declared_boards(workspace_id)
                 if board.slot == DEFAULT_BRAIN_SLOT and board.clone_url == url and has_brain_here(board)), None)


def _fold_local_brain(workspace_id: str, issued_at: str) -> Board | None:
    """Fold a LOCAL-ONLY workspace brain's rows into the adopted declared ``brain`` (RT-WORK-ADOPTED-BRAIN-BESIDE-LOCAL).

    A machine that made its own local brain before the promoted declaration synced in would otherwise list two
    ``brain`` boards, the local one's rows unreachable by slot. Once a declared ``brain`` is bound here, every
    local row is appended to the adopted brain's queue note in ONE writer commit, IDs and lines kept, and the
    binding then records the remote as declared (as on the promoting machine), so the local board is no
    longer listed. A refusal (an ID already in the adopted brain, a grammar defect, a push failure) is a
    receipt, backs the fold off for ``PROMOTE_RETRY_S`` and leaves both boards as they were: no row is dropped.
    None when there is nothing to fold. A local brain that WAS this repository's (``let_go_at``: let go of, and the
    realm taken in again since) gives only the rows written here since; the others are the shared ones already.
    """

    record = read_binding(workspace_id)
    local = default_board(workspace_id)
    url = (_declared_brain(workspace_id).get("repo") or {}).get("clone_url")
    if record is None or record.get("remote_url") or local is None or not url or let_go_of(record, url):
        return None
    refused_at = stamp_epoch((record.get("fold_refused") or {}).get("at"))
    if refused_at is not None and time.time() - refused_at < PROMOTE_RETRY_S:
        return None
    adopted = _declared_brain_board(workspace_id, url)
    if adopted is None:
        return None
    own = _rows_since(local, adopted, record.get("let_go_at"))
    try:
        commit = _append_rows(adopted, local, workspace_id, own, after=record.get("let_go_at"))
    except WorkRefused as refused:
        _write_binding(workspace_id, {**record, "fold_refused": {"reason": refused.reason.value, "at": issued_at}})
        receipts.emit("work.brain_fold_refused", workspace_id=workspace_id, reason=refused.reason.value,
                      detail=refused.detail)
        return None
    _write_binding(workspace_id, {**record, "remote_url": url, "declaration": {"state": "declared"},
                                  "let_go_at": None, "folded_into": url, "folded_at": issued_at, "fold_commit": commit,
                                  "fold_refused": None})
    receipts.emit("work.brain_folded", workspace_id=workspace_id, url=url, rows=len(own), commit=commit)
    return _declared_brain_board(workspace_id, url)


def _rows_since(local: Board, adopted: Board, let_go_at: str | None) -> list[Row]:
    """The rows of ``local`` to fold; all of them, or those neither at the commit it let go at nor in ``adopted``."""

    from agent_runtime.vocabulary import run_git

    found = board_rows(local)
    if let_go_at is None:
        return found
    shared = ids_in_brain(adopted)
    for note in {row.ref.note for row in found}:
        then = run_git(["show", f"{let_go_at}:{note}"], repo=local.checkout, timeout=60)
        shared |= {row.ref.id for row in parse_note(str(then.stdout), slot=local.slot, note=note)}
    # MUTATION: answer ``found`` and test_somebody_let_in_again_before_the_leave_was_finished's fold is refused.
    return [row for row in found if row.ref.id not in shared]


def ensure_default_brain(workspace_id: str, *, issued_at: str) -> Board:
    """The workspace's own brain, created when it has none — whatever repo brains its slots bind
    (RT-WORK-WORKSPACE-BRAIN-KEPT). Idempotent: a live binding returns its board."""

    return ensure_with_result(workspace_id, issued_at=issued_at)[0]


def ensure_with_result(workspace_id: str, *, issued_at: str) -> tuple[Board, bool]:
    """Serialize the binding check and skeleton commit across sessions and processes."""
    from agent_runtime.store import board_lock
    from agent_runtime.vocabulary import HarnessLockUnavailable

    try:
        with board_lock("work-default-" + workspace_id):
            return _ensure(workspace_id, issued_at)
    except HarnessLockUnavailable as exc:
        raise WorkRefused(Reason.INDEX_LOCKED) from exc


def _ensure(workspace_id: str, issued_at: str) -> tuple[Board, bool]:
    # MUTATION: drop it and test_a_board_an_older_build_left_connected's "never opened it" joins the shared board.
    let_go_if_left(workspace_id)
    root = default_brain_dir(workspace_id)
    record = read_binding(workspace_id)
    if record is not None:
        _settle_pending(workspace_id, record, issued_at)
    adopted = _adopt_declared_brain(workspace_id, root, issued_at) or _fold_local_brain(workspace_id, issued_at)
    if adopted is not None:
        return adopted, False
    record = read_binding(workspace_id)
    if record is not None and (Path(str(record["path"])) / ".git").exists():
        return _default(workspace_id), False
    machine = this_machine()
    root.mkdir(parents=True, exist_ok=True)
    skeleton(root)
    _commit_skeleton(root, workspace_id, machine)
    _write_binding(workspace_id, {"slot": DEFAULT_BRAIN_SLOT, "path": str(root), "brain_dir": QUEUE_DIR,
                                  "default_branch": "main", "created_at": issued_at, "machine": machine,
                                  "remote_url": None,
                                  **{key: held for key in ("left_remote", "left_document")
                                     if (held := (record or {}).get(key))}})
    return _default(workspace_id), True


def _default(workspace_id: str) -> Board:
    """The live default board, or — once promoted and declared — the declared slot ``brain`` bound here."""

    board = default_board(workspace_id) or next(
        (found for found in declared_boards(workspace_id)
         if found.slot == DEFAULT_BRAIN_SLOT and has_brain_here(found)), None)
    if board is None:
        raise WorkRefused(Reason.NO_BRAIN, "the default brain's binding did not read back")
    return board
