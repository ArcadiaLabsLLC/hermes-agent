"""What the default brain's remote looks like from here.

``ensure_default_brain`` never promotes: on a connected machine ``remote_state`` OFFERS the remote
(``reason: remote_offered`` + ``git_account``) and Eternia shows the press. A refusal is recorded
(``promote_refused``) and read as ``remote_refused``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent_runtime.observability import receipts
from agent_runtime.workspaces import stamp_epoch
from agent_runtime.work.boards.work_store.board import DEFAULT_BRAIN_SLOT, PERSONAL_BOARD_ID, declaration_state, read_binding
from agent_runtime.work.boards.work_store.brain_naming import free_brain_repo_name
from agent_runtime.work.boards.work_store.brain_skeleton import _write_binding
from agent_runtime.work.boards.work_store.checked_out import branch_kept_here
from agent_runtime.work.boards.work_store.reasons import Reason

__layer__ = "stores"
__all__ = [
    "PROMOTE_RETRY_S",
    "REMOTE_OFFERED",
    "detach_left_remote",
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
    None when the brain had no remote.

    The local copy is the member's (owner 2026-11-12), so its Work writes stay on this machine: the brain's git
    remotes at that URL are removed (history kept, ``branch.*`` upstreams with them), the slot ``brain`` the
    workspace's slot document declared for that URL is tombstoned, and the binding goes back to a local brain
    (no ``remote_url``, no declaration) recording ``left_remote`` ``{url, at}``. The board is then the default
    board, ``local``: the writer advances the branch and pushes nowhere. Nothing promotes on its own, and
    ``remote_state`` does not offer it a remote (owner 2026-11-12): it stays on this machine until the member
    promotes it by hand (``promote_default_brain``, which clears ``left_remote``). A re-join brings the team's brain back with the fresh realm, adopted as a second
    machine adopts it."""

    from agent_runtime.vocabulary import run_git
    from agent_runtime.workspaces import live_slots, load_document, write_document

    record = read_binding(workspace_id)
    url = (record or {}).get("remote_url")
    if record is None or not url:
        return None
    root, branch = Path(str(record["path"])), str(record.get("default_branch") or "main")
    if (root / ".git").exists():
        # Every task the board listed stays listed.
        # MUTATION: take the remote away first and test_a_let_go_board_lists_what_it_listed lists nothing.
        branch, whole = branch_kept_here(run_git, root, branch)
        receipts.emit("work.board_let_go", workspace_id=workspace_id, branch=branch, tasks_incomplete=not whole)
        listed = run_git(["remote"], repo=root, timeout=60)
        for name in str(listed.stdout).split():
            # The configured URL, not ``get-url``'s: that one is rewritten by any ``url.*.insteadOf``.
            named = run_git(["config", "--get", f"remote.{name}.url"], repo=root, timeout=60)
            # MUTATION: skip this removal and test_a_left_realms_promoted_brain_pushes_nowhere reddens.
            if str(named.stdout).strip() == url:
                run_git(["remote", "remove", name], repo=root, timeout=60)
    document = load_document(workspace_id)
    slot = live_slots(document).get(DEFAULT_BRAIN_SLOT)
    if slot is not None and (slot.get("repo") or {}).get("clone_url") == url:
        document["slots"][DEFAULT_BRAIN_SLOT] = {**slot, "removed_at": at}
        write_document(workspace_id, document)
    _write_binding(workspace_id, {**record, "default_branch": branch, "remote_url": None, "declaration": None,
                                  "promoted_at": None,
                                  "remote_owner": None, "promote_refused": None,
                                  "left_remote": {"url": url, "at": at}})
    return url
