"""Promotion of the default brain to a remote, only when the person asks.

**Promotion** (``RT-WORK-DEFAULT-BRAIN-REMOTE``, plan ``p10-work-2026-10-19.md`` §2.5) is the one door from
binding to slot, and it opens only when the person asks (``runtime.work.create_brain`` with ``promote: true``;
owner sitting 2026-11-02 on Eternia ``MC-BRAIN-MAKE-REMOTE-ON-GIT-CONNECT``: "never silent, never automatic",
which retired the 2026-10-18 automatic promotion — RT-BRAIN-REMOTE-ONLY-WHEN-ASKED, after QA serves made
repositories in a signed-in account). ``promote_default_brain``: the machine's own GitHub chain answers an account
(``git_host_account.connected_github``) → a PRIVATE ``eternia-work-<slug>`` repo is created — or, when the login
already has that name, the first free ``eternia-work-<slug>-<n>`` the offer named (``free_brain_repo_name``,
RT-BRAIN-REMOTE-OFFER-NAMES-A-FREE-REPOSITORY: a name already there may be another machine's brain; an existing
repository is still refused ``remote_exists``, never adopted) → ``git_remote_adopt.adopt_remote`` pushes
the brain with upstream → the binding records ``remote_url`` → slot ``brain`` is declared with
``workspace_slots.declare_one_slot`` and bound here where ``require_publish_right(ws, None)`` passes,
else the entry is STAGED in the binding (``declaration.state == "pending"``) for the Launcher's next
credentialed ``slots.declare``.
A refusal is recorded (``promote_refused``) and read as ``remote_refused``.
The PERSONAL board promotes the same way, only on the press, to the fixed ``eternia-work-personal``
(RT-PERSONAL-BRAIN-PROMOTE, retiring the 2026-10-26 "never gets a remote" contract); it has no slot document, so
its remote stays the binding's and the board stays ``default_board``'s. With no slot document no sync brings it to a
SECOND machine, so that machine's press meets the repository its first machine made: it JOINS it when it is private
and carries the skeleton's two notes, appending the local rows in one commit (``_adopt_personal_remote``,
RT-PERSONAL-BRAIN-PRESS-ON-A-SECOND-MACHINE-HITS-ITS-OWN-REPOSITORY); any other repository of that name stays
``remote_exists``.
Pinned by ``tests/agent_runtime/work_store/test_default_brain.py``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.workspaces import REASON_REALM_PUBLISH_DENIED, SlotRefused
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store.board import (
    DEFAULT_BRAIN_SLOT,
    PERSONAL_BOARD_ID,
    Board,
    board_rows,
    default_board,
    read_binding,
)
from agent_runtime.work.boards.work_store.brain_naming import PERSONAL_REPO_NAME, _free_names, free_brain_repo_name
from agent_runtime.work.boards.work_store.brain_skeleton import QUEUE_DIR, QUEUE_NOTE, _skeleton_notes, _write_binding, this_machine
from agent_runtime.work.boards.work_store.grammar import Row
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = [
    "promote_default_brain",
]

#: An adopter refusal as a Work refusal.
_ADOPT_REASONS = {"url_mismatch": Reason.URL_MISMATCH, "remote_diverged": Reason.REMOTE_DIVERGED,
                  "fetch_failed": Reason.FETCH_FAILED, "push_failed": Reason.PUSH_REFUSED,
                  "not_a_repo": Reason.NO_BRAIN}


def _brain_entry(url: str) -> dict[str, Any]:
    return {"name": DEFAULT_BRAIN_SLOT, "repo": {"clone_url": url, "default_branch": "main"},
            "toolchain": {"kind": "brain"},
            "context": {"role": "brain", "files": [], "brain_dir": QUEUE_DIR, "gate": []}}


def _declare_brain_slot(workspace_id: str, url: str, root: Path, issued_at: str) -> dict[str, Any]:
    """Declare slot ``brain`` and bind it here when this machine may publish; else STAGE the entry."""

    from agent_runtime.workspaces import bind, declare_one_slot, require_publish_right

    entry = _brain_entry(url)
    try:
        require_publish_right(workspace_id, None)
    except SlotRefused as refused:
        if refused.reason != REASON_REALM_PUBLISH_DENIED:
            raise
        return {"state": "pending", "slot": entry}
    declare_one_slot(workspace_id, entry, issued_at=issued_at, machine=this_machine())
    bind(workspace_id, DEFAULT_BRAIN_SLOT, str(root), issued_at=issued_at)
    return {"state": "declared"}


def _refuse_promotion(workspace_id: str, reason: Reason, detail: str, *, issued_at: str,
                      back_off: bool) -> WorkRefused:
    if back_off:
        record = read_binding(workspace_id) or {}
        _write_binding(workspace_id, {**record, "promote_refused": {"reason": reason.value, "at": issued_at}})
    receipts.emit("work.brain_promote_refused", workspace_id=workspace_id, reason=reason.value)
    return WorkRefused(reason, detail)


def promote_default_brain(workspace_id: str, *, issued_at: str) -> dict[str, Any]:
    """Give the live default brain a private GitHub remote and declare it as slot ``brain`` (module docstring)."""

    from agent_runtime.work.boards.work_store.git_host_account import (
        GitHostRefused,
        connected_github,
        create_private_repo,
    )
    from agent_runtime.realm_git import AdoptRefused, adopt_remote

    record = read_binding(workspace_id)
    if record is None:
        raise WorkRefused(Reason.NO_BRAIN, "no live default brain to promote")
    if record.get("remote_url"):
        return {"outcome": "already", "url": record["remote_url"], "declaration": record.get("declaration")}
    root = Path(str(record["path"]))
    account = connected_github()
    if account is None:
        raise _refuse_promotion(workspace_id, Reason.NEEDS_GIT_ACCOUNT, "no GitHub credential on this machine answers",
                                issued_at=issued_at, back_off=False)
    try:
        url = create_private_repo(account, free_brain_repo_name(workspace_id, account, fresh=True))
        adopt_remote(root, url, branch=str(record.get("default_branch") or "main"))
    except GitHostRefused as refused:
        _free_names.pop((str(account.login), workspace_id), None)  # the next offer looks again
        if workspace_id == PERSONAL_BOARD_ID and refused.reason is Reason.REMOTE_EXISTS:
            try:
                # MUTATION: skip this join and test_a_second_machines_personal_press_joins_its_first_machines_
                # repository reddens ``remote_exists`` (the refusal the row reported).
                joined = _adopt_personal_remote(record, account, issued_at)
            except WorkRefused as clash:
                raise _refuse_promotion(workspace_id, clash.reason, clash.detail, issued_at=issued_at,
                                        back_off=True) from None
            if joined is not None:
                receipt = receipts.emit("work.brain_promoted", workspace_id=workspace_id, url=joined,
                                        declaration="personal")
                return {"outcome": "joined", "url": joined, "declaration": {"state": "personal"},
                        "receipt": receipt}
        raise _refuse_promotion(workspace_id, refused.reason, refused.detail, issued_at=issued_at,
                                back_off=True) from None
    except AdoptRefused as refused:
        raise _refuse_promotion(workspace_id, _ADOPT_REASONS.get(refused.reason, Reason.PUSH_REFUSED),
                                refused.detail, issued_at=issued_at, back_off=True) from None
    # The member asked for a repository: the left realm's record ends here.
    _write_binding(workspace_id, {**record, "remote_url": url, "promoted_at": issued_at,
                                  "remote_owner": account.login, "promote_refused": None, "left_remote": None})
    if workspace_id == PERSONAL_BOARD_ID:
        # The personal board belongs to no workspace's slot document: its remote is the binding's alone, and the
        # board stays the binding's (``default_board``), now pushing to the person's own repository.
        declaration = {"state": "personal"}
    else:
        declaration = _declare_brain_slot(workspace_id, url, root, issued_at)
        _write_binding(workspace_id, {**(read_binding(workspace_id) or {}), "declaration": declaration})
    receipt = receipts.emit("work.brain_promoted", workspace_id=workspace_id, url=url,
                            declaration=declaration["state"])
    return {"outcome": "promoted", "url": url, "declaration": declaration, "receipt": receipt}


def _adopt_personal_remote(record: dict[str, Any], account: Any, issued_at: str) -> str | None:
    """The person's own ``eternia-work-personal``, made by their FIRST machine, joined by this one's press
    (RT-PERSONAL-BRAIN-PRESS-ON-A-SECOND-MACHINE-HITS-ITS-OWN-REPOSITORY): the personal board declares no slot,
    so no sync brings it here and the press's create met ``remote_exists``. The repository is cloned beside the
    local brain only when it is PRIVATE and carries the personal skeleton's two notes (:func:`skeleton`); the
    local rows are appended in one commit, IDs kept, and the binding moves to the clone. The URL, or None (not
    the person's brain: the press stays refused ``remote_exists``). A clash or a push failure raises
    :class:`WorkRefused` with the binding and both brains as they were."""

    from contextlib import ExitStack
    from dataclasses import replace

    from utils import rmtree_readonly

    from agent_runtime.vocabulary import run_git
    from agent_runtime.work.boards.work_store.git_host_account import private_repo_url
    from agent_runtime.realm_git import AdoptRefused, adopt_remote

    url = private_repo_url(account, PERSONAL_REPO_NAME)
    local = default_board(PERSONAL_BOARD_ID)
    if url is None or local is None:
        return None
    root = Path(str(record["path"]))
    branch = str(record.get("default_branch") or "main")
    target = root.with_name(root.name + "-remote")
    with ExitStack() as staging:
        # A sibling could hold another press's work or the only copy of a prior checkout.
        try:
            target.mkdir()
        except FileExistsError:
            raise WorkRefused(Reason.WORKTREE_DIRTY, f"would overwrite {target}") from None
        staging.callback(rmtree_readonly, target)
        if run_git(["init", "-q", "-b", branch], repo=target, timeout=60).returncode:
            raise WorkRefused(Reason.NO_BRAIN, "could not initialize the personal board checkout")
        try:
            adopt_remote(target, url, branch=branch)
        except AdoptRefused:
            return None
        if not all(note.is_file() for note in _skeleton_notes(target)):
            return None
        # Readers must see the local board until the fold succeeds. A binding write
        # can fail after publication, so never roll back its checkout from here on.
        adopted = replace(local, checkout=target, read_root=target, local=False, clone_url=url)
        commit = _append_rows(adopted, local, PERSONAL_BOARD_ID)
        staging.pop_all()
    _write_binding(PERSONAL_BOARD_ID, {
        **record, "path": str(target), "remote_url": url, "promoted_at": issued_at,
        "remote_owner": account.login, "promote_refused": None, "left_remote": None,
        "joined_from": str(root), "joined_at": issued_at, "fold_commit": commit,
    })
    receipts.emit("work.brain_joined", workspace_id=PERSONAL_BOARD_ID, url=url, rows=len(board_rows(local)),
                  commit=commit)
    return url


def _append_rows(adopted: Board, local: Board, workspace_id: str, rows: list[Row] | None = None, *,
                 after: str | None = None) -> str | None:
    """Append every row of ``local`` (or ``rows`` of them, written ``after`` a commit) to ``adopted``'s queue note in ONE writer commit, IDs and lines kept;
    the commit (None: no rows). A clash, a grammar defect or a push failure raises :class:`WorkRefused`."""

    from agent_runtime.work.boards.work_store.grammar import Op, RowRef
    from agent_runtime.work.boards.work_store.writer import RowOp, Writer

    rows = board_rows(local) if rows is None else rows
    if not rows:
        return None
    first = next((row.ref.id for row in rows if row.ref.id), None)
    machine = this_machine()
    request = re.sub(r"[^A-Za-z0-9_.:-]+", "-", 
                     f"brain-fold.{(after or '')[:12]}{roots.safe_path_token(workspace_id)}.{machine}")[:200]
    ref = RowRef(DEFAULT_BRAIN_SLOT, f"{QUEUE_DIR}/{QUEUE_NOTE}", str(first or ""))
    receipt = Writer(adopted, machine_id=machine).apply(
        RowOp(ref, Op.APPEND, "harness", request, {"rows": [row.raw for row in rows], "files": {}}))
    return receipt.commit
