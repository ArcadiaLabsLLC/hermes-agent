"""What the default brain's remote looks like from here.

``ensure_default_brain`` never promotes: on a connected machine ``remote_state`` OFFERS the remote
(``reason: remote_offered`` + ``git_account``) and Eternia shows the press. A refusal is recorded
(``promote_refused``) and read as ``remote_refused``.
"""

from __future__ import annotations

import re
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent_runtime.workspaces import stamp_epoch
from agent_runtime.work.boards.work_store.board import (
    DEFAULT_BRAIN_SLOT,
    PERSONAL_BOARD_ID,
    declaration_state,
    let_go_of,
    read_binding,
    workspace_boards,
)
from agent_runtime.work.boards.work_store.brain_naming import free_brain_repo_name
from agent_runtime.work.boards.work_store.brain_skeleton import _write_binding, this_machine
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = [
    "PROMOTE_RETRY_S",
    "REMOTE_OFFERED",
    "detach_left_remote",
    "let_in_again",
    "retire_left_slot",
    "remote_state",
]

#: How long a refused fold of a local brain into an adopted one waits before trying again, and the
#: ``retry_after`` a refused promotion reports (a press may retry at once).
PROMOTE_RETRY_S = 24 * 3600
#: ``remote_state``'s reason for a local brain on a connected machine: a remote is offered, not made.
REMOTE_OFFERED = "remote_offered"


def remote_state(workspace_id: str, *, include_offer: bool = True) -> dict[str, Any] | None:
    """The live default brain's remote state for ``capabilities`` (None: nothing to add to the caller's word).

    ``remote`` (declared), ``remote_pending_declare`` (+ ``clone_url``, ``slot``), ``remote_refused``
    (+ ``reason``, ``retry_after``); a local brain stays ``present`` (the tree's word for the plan's ``local``)
    with ``reason: needs_git_account`` on an unconnected machine and ``reason: remote_offered`` +
    ``git_account`` (the login a press would create the repository under) + ``repo_name`` (the free name it would
    create, :func:`free_brain_repo_name`) on a connected one — an offer, never an action (RT-BRAIN-REMOTE-ONLY-WHEN-ASKED). A brain let go of a left server's repository
    (``left_remote``) is not offered: its Work belongs to the team's work (owner 2026-11-12); the press still
    promotes it. Passive Work inventory reads set include_offer=False and only read the recorded state.
    """

    from agent_runtime.work.boards.work_store.git_host_account import connected_github

    record = read_binding(workspace_id)
    if record is None:
        return None
    url, state = record.get("remote_url"), declaration_state(record)
    if url and (state == "declared" or workspace_id == PERSONAL_BOARD_ID):
        return {"state": "remote", "clone_url": url}
    if url and state == "pending":
        return {"state": "remote_pending_declare", "clone_url": url,
                "slot": (record.get("declaration") or {}).get("slot")}
    refused = record.get("promote_refused") or {}
    at = stamp_epoch(refused.get("at"))
    if not url and refused.get("reason") and at is not None:
        retry = datetime.fromtimestamp(at, UTC) + timedelta(seconds=PROMOTE_RETRY_S)
        return {"state": "remote_refused", "reason": refused["reason"],
                "retry_after": retry.isoformat(timespec="seconds")}
    if url or not include_offer:
        return None
    account = connected_github()
    if account is None:
        return {"state": "present", "reason": Reason.NEEDS_GIT_ACCOUNT.value}
    # MUTATION: drop this hold and test_a_left_realms_brain_stays_local_until_the_member_promotes_it reddens.
    if record.get("left_remote"):
        return None
    return {"state": "present", "reason": REMOTE_OFFERED, "git_account": account.login,
            "repo_name": free_brain_repo_name(workspace_id, account)}


def detach_left_remote(workspace_id: str, *, at: str) -> str | None:
    """The workspace's brain stops reaching the server's shared task repository: the realm it belongs to was left
    (``realm_leave.make_realm_local``; RT-LEFT-REALM-BRAIN-STILL-PUSHES-TO-THE-TEAM). Returns the URL let go, or
    None when the brain had no remote. The computer that made the repository knows it from its binding, one that
    joined it from the declared slot's folder, which may be a checkout the person had already.

    The local copy is the member's (owner 2026-11-12), so its Work writes stay on this machine: the brain's git
    remotes at that URL are removed (history kept, ``branch.*`` upstreams with them), the folder is no longer the
    slot ``brain``'s, and the binding goes back to a local brain (no ``remote_url``, no declaration) recording
    ``left_remote`` ``{url, at, head}``. Nothing of this leaves the machine: the slot document that declared the URL is
    :func:`retire_left_slot`'s. The board is then the default
    board, ``local``: the writer advances the branch and pushes nowhere. Nothing promotes on its own, and
    ``remote_state`` does not offer it a remote (owner 2026-11-12): it stays on this machine until the member
    promotes it by hand (``promote_default_brain``, which clears ``left_remote``). A re-join brings the team's brain back with the fresh realm, adopted as a second
    machine adopts it."""

    from agent_runtime.vocabulary import run_git
    from agent_runtime.work.boards.work_store.writer import Writer
    from agent_runtime.workspaces import bound_path, live_slots, load_document, write_fill

    record = read_binding(workspace_id)
    slot = live_slots(load_document(workspace_id)).get(DEFAULT_BRAIN_SLOT) or {}
    declared = (slot.get("repo") or {}).get("clone_url")
    # A computer that joined the board has it as the slot's folder alone: no record of its own. Its record may also
    # name another repository than the slot does (one it made and never declared, or a slot declared anew since).
    # MUTATION: read the record alone and test_a_leave_keeps_new_work_here_and_a_second_call_finishes_it's joined
    # computer pushes on; read either one alone and the computer that holds two keeps a remote.
    urls = [url for url in (declared, (record or {}).get("remote_url")) if url]
    if not urls:
        return None
    here = bound_path(DEFAULT_BRAIN_SLOT, workspace_id=workspace_id) if declared else None
    roots = list(dict.fromkeys(root for root in (here, Path(str(record["path"])) if record else None)
                               if root is not None and (root / ".git").exists()))
    boards = [board for board in workspace_boards(workspace_id) if board.checkout in roots and board.brain_dir]
    with ExitStack() as held:
        for board in {str(board.checkout): board for board in boards}.values():
            # A write under way ends first; one that cannot be waited out refuses, and nothing was let go.
            held.enter_context(Writer(board, machine_id=this_machine()).admitted())
        for root in roots:
            _remove_remotes(root, urls)
        if boards or record is not None:
            board = next((board for root in roots for board in boards if board.checkout == root), None)
            head = str(run_git(["rev-parse", "HEAD"], repo=board.checkout, timeout=60).stdout).strip() if board else None
            _write_binding(workspace_id, {
                "slot": DEFAULT_BRAIN_SLOT, "created_at": at, "machine": this_machine(), **(record or {}),
                **({"path": str(board.checkout), "brain_dir": board.brain_dir, "default_branch": board.default_branch}
                   if board is not None else {}),
                "remote_url": None, "declaration": None, "promoted_at": None, "remote_owner": None,
                "promote_refused": None, "let_go_at": None,
                # A second call keeps the first one's moment: what was written since is this machine's own.
                "left_remote": record["left_remote"] if let_go_of(record, declared)
                else {"url": urls[0], "at": at, "head": (record or {}).get("let_go_at") or head}})
        if here is not None:
            write_fill(DEFAULT_BRAIN_SLOT, None, workspace_id=workspace_id)
    return urls[0]


def let_in_again(workspace_id: str, *, granted_at: datetime) -> None:
    """The server grants the workspace's realm to this install again, asked after the board let go and before the
    leave was finished: the shared board is one to join again, by the person's press as on any computer. The one
    thing that ends ``left_remote`` besides the person's own new repository."""

    record = read_binding(workspace_id) or {}
    left = record.get("left_remote") or {}
    at = stamp_epoch(left.get("at"))
    if at is not None and at < granted_at.timestamp():
        _write_binding(workspace_id, {**record, "left_remote": None, "let_go_at": left.get("head")})


def retire_left_slot(workspace_id: str, *, at: str) -> None:
    """The slot ``brain`` that declared the repository let go of leaves this copy's slot document, once the copy is
    the member's own. Before that the document is still the shared one: a publish would carry the removal to it."""

    from agent_runtime.workspaces import live_slots, load_document, write_document

    document = load_document(workspace_id)
    slot = live_slots(document).get(DEFAULT_BRAIN_SLOT)
    if slot is not None and let_go_of(read_binding(workspace_id), (slot.get("repo") or {}).get("clone_url")):
        document["slots"][DEFAULT_BRAIN_SLOT] = {**slot, "removed_at": at}
        write_document(workspace_id, document)


def _remove_remotes(root: Path, urls: list[str]) -> None:
    """Remove each remote of the checkout that reads from or pushes to one of ``urls``; any other stays, as every file does."""

    from agent_runtime.vocabulary import run_git
    from agent_runtime.workspaces import normalize_remote

    for name in str(run_git(["remote"], repo=root, timeout=60).stdout).split():
        # The configured URLs, not ``get-url``'s: that one is rewritten by any ``url.*.insteadOf``.
        named = run_git(["config", "--get-regexp", f"^remote\\.{re.escape(name)}\\.(push)?url$"], repo=root, timeout=60)
        configured = {normalize_remote(line.split(" ", 1)[-1]) for line in str(named.stdout).splitlines()}
        # MUTATION: skip this removal and test_a_left_realms_promoted_brain_pushes_nowhere reddens.
        if configured & {normalize_remote(url) for url in urls}:
            removed = run_git(["remote", "remove", name], repo=root, timeout=60)
            if removed.returncode:
                raise WorkRefused(Reason.WORKTREE_FAILED, f"git kept the remote {name}")
