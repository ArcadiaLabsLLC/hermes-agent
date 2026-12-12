"""The default brain — a workspace whose repos carry no brain still has a todo board (plan §4).

``ensure_default_brain`` writes a two-note skeleton under ``paths.default_brain_dir(ws)``, makes
it a git repository with one commit under hermes's own per-machine identity (``-c`` pairs, never
``git config``) and records a MACHINE-LOCAL binding, ``board.binding_path(ws)``
(``{slot, path, brain_dir, default_branch, created_at, machine, remote_url}``). It is
not a declared slot in the realm-synced slot document, so it works the same in every realm and
never needs the realm publish right (owner ruling 2026-10-18 on ``RT-WORK-DEFAULT-BRAIN-REALM``).
It starts local-only: no remote, nothing pushed.

It is the WORKSPACE's own brain and stays when a repo slot with a brain is bound (owner ruling 2026-11-02,
RT-WORK-WORKSPACE-BRAIN-KEPT, retiring the move into the first repo brain and its ``retire_binding``; a
``retired_into`` an older build wrote is no longer read).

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
credentialed ``slots.declare``. ``ensure_default_brain`` never promotes: on a connected machine
``remote_state`` OFFERS the remote (``reason: remote_offered`` + ``git_account``) and Eternia shows the press.
A refusal is recorded (``promote_refused``) and read as ``remote_refused``. A SECOND machine adopts the declared
slot instead of creating a brain: it clones the remote (``adopt_remote`` into an empty repo), binds
it. A machine that had already made its own LOCAL brain folds that brain's rows into the adopted one once,
in one commit with the IDs kept, and its binding then records the remote as declared
(``_fold_local_brain``, RT-WORK-ADOPTED-BRAIN-BESIDE-LOCAL).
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

import json
import os
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import paths
from agent_runtime.workspaces import REASON_MACHINE_UNIDENTIFIED, REASON_REALM_PUBLISH_DENIED, SlotRefused, bound_path, install_id, resolve_slot, stamp_epoch
from agent_runtime.work.boards.work_store import receipts
from agent_runtime.work.boards.work_store.board import (
    PERSONAL_BOARD_ID,
    DEFAULT_BRAIN_QUEUE_DIR,
    DEFAULT_BRAIN_SLOT,
    Board,
    binding_path,
    board_rows,
    declaration_state,
    declared_boards,
    default_board,
    has_brain_here,
    read_binding,
)
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = [
    "IDENTITY_PAIRS",
    "PROMOTE_RETRY_S",
    "QUEUE_TEMPLATE",
    "TODO_TEMPLATE",
    "brain_repo_name",
    "detach_left_remote",
    "ensure_default_brain",
    "free_brain_repo_name",
    "promote_default_brain",
    "remote_state",
    "skeleton",
]

#: How long a refused fold of a local brain into an adopted one waits before trying again, and the
#: ``retry_after`` a refused promotion reports (a press may retry at once).
PROMOTE_RETRY_S = 24 * 3600
#: ``remote_state``'s reason for a local brain on a connected machine: a remote is offered, not made.
REMOTE_OFFERED = "remote_offered"
#: An adopter refusal as a Work refusal.
_ADOPT_REASONS = {"url_mismatch": Reason.URL_MISMATCH, "remote_diverged": Reason.REMOTE_DIVERGED,
                  "fetch_failed": Reason.FETCH_FAILED, "push_failed": Reason.PUSH_REFUSED,
                  "not_a_repo": Reason.NO_BRAIN}

BRAIN_FOLDER = "Work_Brain"
QUEUE_DIR = DEFAULT_BRAIN_QUEUE_DIR
QUEUE_NOTE = "work-queue.md"

TODO_TEMPLATE = """---
type: moc
tags: [moc, work]
---

# TODO

The master pointer list; it holds no rows. This workspace's tasks are the rows of
[[work-queue]] (`20 — Active Initiatives/work-queue.md`).

```dataview
TABLE program, status FROM "Work_Brain/20 — Active Initiatives" WHERE type = "queue"
```
"""

QUEUE_TEMPLATE = """---
type: queue
program: work
status: open
tags: [queue, program/work]
---

# Work queue

Row grammar (Harness_Brain ADR 0011, the launcher's ADR 0025): `- **`<ID>` — <title>** · … · <status>`,
one line, a unique ID, EXACTLY ONE of `READY <date>` / `BLOCKED <date>: <reason> — …` /
`DEFERRED <date>: …` / `NEEDS PLAN <date>: …` / `LIVE CHECK <date>: …` / `DECISION <date>: <question>`;
a claim is `**TAKEN <date> <who>**`.
"""

def IDENTITY_PAIRS(machine: str) -> tuple[str, str]:
    """Hermes's own commit identity on this machine, as ``git -c`` pairs (never written to a config)."""

    return ("user.name=Eternia Harness", f"user.email=harness+{machine}@eternia.local")


def skeleton(root: Path) -> list[Path]:
    """Write the two notes under ``root`` (an existing note is left as it is); the paths, TODO first."""

    notes = list(zip(_skeleton_notes(root), (TODO_TEMPLATE, QUEUE_TEMPLATE), strict=True))
    for path, text in notes:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(text, encoding="utf-8", newline="\n")
    return [path for path, _ in notes]


def _brain_git(args: list[str], *, root: Path, machine: str, reason: Reason) -> str:
    from agent_runtime.vocabulary import run_git

    done = run_git(args, repo=root, config=IDENTITY_PAIRS(machine), timeout=60)
    if done.returncode != 0:
        raise WorkRefused(reason, f"git {args[0]}: {str(done.stderr or '').strip()[-200:]}")
    return str(done.stdout or "")


def _commit_skeleton(root: Path, workspace_id: str, machine: str) -> None:
    """``init`` (once) → ``add -A`` → ``commit`` when anything is staged; no remote, ever."""

    if not (root / ".git").exists():
        _brain_git(["init", "-q", "-b", "main"], root=root, machine=machine, reason=Reason.COMMIT_FAILED)
    _brain_git(["add", "-A"], root=root, machine=machine, reason=Reason.COMMIT_FAILED)
    if _brain_git(["status", "--porcelain"], root=root, machine=machine, reason=Reason.COMMIT_FAILED).strip():
        _brain_git(["commit", "-q", "-m", f"work: default brain for {workspace_id}"], root=root, machine=machine,
             reason=Reason.COMMIT_FAILED)


def this_machine() -> str:
    """This namespace's install id (the commit identity and branch prefix — per namespace, so two namespaces
    on one PC never cut one branch name of a shared clone; RT-MACHINE-ID), refused ``machine_identity_unavailable`` as a Work refusal;
    the one owner of that wrapper (the batch dispatcher, the serve scheduler and ``work.store.writer_for``
    read it). Whether git is shipped is the lanes caller's check."""

    try:
        return install_id()
    except SlotRefused as exc:
        raise WorkRefused(Reason.MACHINE_UNIDENTIFIED, exc.detail or REASON_MACHINE_UNIDENTIFIED) from exc


def _write_binding(workspace_id: str, record: dict[str, Any]) -> None:
    path = binding_path(workspace_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)
    from agent_runtime.install_roots import changed

    changed("default_brain.binding")


#: The personal brain's repository: FIXED, one per account (RT-PERSONAL-BRAIN-PROMOTE, RULED 2026-11-12 under
#: the owner's standing order — predictable, so a second machine can find it; the offer names it before the press).
PERSONAL_REPO_NAME = "eternia-work-personal"


def brain_repo_name(workspace_id: str) -> str:
    """``eternia-work-<workspace slug>`` (else the workspace's path token), lower-case ``[a-z0-9._-]``, ≤ 100 chars;
    the personal board's is ``PERSONAL_REPO_NAME``."""

    from agent_runtime.store import WorkspaceStore

    if workspace_id == PERSONAL_BOARD_ID:
        return PERSONAL_REPO_NAME

    try:
        slug = str(WorkspaceStore().get(workspace_id).slug or "")
    except Exception:  # a workspace with no record still names its brain
        slug = ""
    token = re.sub(r"[^a-z0-9._-]+", "-", (slug or paths.safe_path_token(workspace_id)).lower()).strip("-.")
    return ("eternia-work-" + (token or "workspace"))[:100]


#: How many names the free-name check tries: ``eternia-work-<slug>``, then ``-2`` … ``-9``.
FREE_NAME_TRIES = 9
#: ``(login, workspace) -> (monotonic at, name)``: the offer's free name, memoised like the account probe
#: (``git_host_account.CONNECTED_TTL_S``) — ``capabilities`` reads the offer often and each try is a GitHub read.
_free_names: dict[tuple[str, str], tuple[float, str]] = {}


def reset_free_name_cache() -> None:
    _free_names.clear()


def free_brain_repo_name(workspace_id: str, account: Any, *, fresh: bool = False) -> str:
    """The repository name a press would create under ``account``: :func:`brain_repo_name` when the login has no
    repository of that name, else the first of ``<name>-2`` … ``<name>-9`` it lacks
    (RT-BRAIN-REMOTE-OFFER-NAMES-A-FREE-REPOSITORY; seen 2026-11-15: the offer named ``eternia-work-default``, which
    the login already had, and the press could only answer ``remote_exists``). A name GitHub cannot answer for is
    offered as it is (the press finds out); with every try taken the last is named and the press refuses it. Never
    an adoption: an existing repository may be another machine's brain. The personal board's name is FIXED
    (``PERSONAL_REPO_NAME``) and never probed. ``fresh`` (the press) skips the memo."""

    from agent_runtime.workspaces import CONNECTED_TTL_S, repo_exists

    base = brain_repo_name(workspace_id)
    if workspace_id == PERSONAL_BOARD_ID:
        return base
    key = (str(account.login), workspace_id)
    memo = _free_names.get(key)
    if not fresh and memo is not None and time.monotonic() - memo[0] < CONNECTED_TTL_S:
        return memo[1]
    name = base
    for attempt in range(1, FREE_NAME_TRIES + 1):
        suffix = "" if attempt == 1 else f"-{attempt}"
        name = base[: 100 - len(suffix)] + suffix
        # MUTATION: treat every name as free (``if True``) and test_an_offer_skips_a_name_the_login_already_has reddens.
        if repo_exists(account, name) is not True:
            break
    _free_names[key] = (time.monotonic(), name)
    return name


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

    from agent_runtime.workspaces import GitHostRefused, connected_github, create_private_repo
    from agent_runtime.workspaces import AdoptRefused, adopt_remote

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
    from agent_runtime.workspaces import AdoptRefused, adopt_remote

    declared = _declared_brain(workspace_id)
    repo = declared.get("repo") or {}
    url, branch = repo.get("clone_url"), str(repo.get("default_branch") or "main")
    here = bound_path(DEFAULT_BRAIN_SLOT, workspace_id=workspace_id)
    if not url or (here is not None and here.is_dir()) or (read_binding(workspace_id) or {}).get("remote_url") == url:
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
    None when there is nothing to fold.
    """

    record = read_binding(workspace_id)
    local = default_board(workspace_id)
    url = (_declared_brain(workspace_id).get("repo") or {}).get("clone_url")
    if record is None or record.get("remote_url") or local is None or not url:
        return None
    refused_at = stamp_epoch((record.get("fold_refused") or {}).get("at"))
    if refused_at is not None and time.time() - refused_at < PROMOTE_RETRY_S:
        return None
    adopted = _declared_brain_board(workspace_id, url)
    if adopted is None:
        return None
    lines = [row.raw for row in board_rows(local)]
    try:
        commit = _append_rows(adopted, local, workspace_id)
    except WorkRefused as refused:
        _write_binding(workspace_id, {**record, "fold_refused": {"reason": refused.reason.value, "at": issued_at}})
        receipts.emit("work.brain_fold_refused", workspace_id=workspace_id, reason=refused.reason.value,
                      detail=refused.detail)
        return None
    _write_binding(workspace_id, {**record, "remote_url": url, "declaration": {"state": "declared"},
                                  "folded_into": url, "folded_at": issued_at, "fold_commit": commit,
                                  "fold_refused": None})
    receipts.emit("work.brain_folded", workspace_id=workspace_id, url=url, rows=len(lines), commit=commit)
    return _declared_brain_board(workspace_id, url)


def _append_rows(adopted: Board, local: Board, workspace_id: str) -> str | None:
    """Append every row of ``local`` to ``adopted``'s queue note in ONE writer commit, IDs and lines kept;
    the commit (None: no rows). A clash, a grammar defect or a push failure raises :class:`WorkRefused`."""

    from agent_runtime.work.boards.work_store.grammar import Op, RowRef
    from agent_runtime.work.boards.work_store.writer import RowOp, Writer

    rows = board_rows(local)
    if not rows:
        return None
    first = next((row.ref.id for row in rows if row.ref.id), None)
    machine = this_machine()
    request = re.sub(r"[^A-Za-z0-9_.:-]+", "-", f"brain-fold.{paths.safe_path_token(workspace_id)}.{machine}")[:200]
    ref = RowRef(DEFAULT_BRAIN_SLOT, f"{QUEUE_DIR}/{QUEUE_NOTE}", str(first or ""))
    receipt = Writer(adopted, machine_id=machine).apply(
        RowOp(ref, Op.APPEND, "harness", request, {"rows": [row.raw for row in rows], "files": {}}))
    return receipt.commit


def _adopt_personal_remote(record: dict[str, Any], account: Any, issued_at: str) -> str | None:
    """The person's own ``eternia-work-personal``, made by their FIRST machine, joined by this one's press
    (RT-PERSONAL-BRAIN-PRESS-ON-A-SECOND-MACHINE-HITS-ITS-OWN-REPOSITORY): the personal board declares no slot,
    so no sync brings it here and the press's create met ``remote_exists``. The repository is cloned beside the
    local brain only when it is PRIVATE and carries the personal skeleton's two notes (:func:`skeleton`); the
    local rows are appended in one commit, IDs kept, and the binding moves to the clone. The URL, or None (not
    the person's brain: the press stays refused ``remote_exists``). A clash or a push failure raises
    :class:`WorkRefused` with the binding and both brains as they were."""

    import shutil

    from agent_runtime.vocabulary import run_git
    from agent_runtime.workspaces import private_repo_url
    from agent_runtime.workspaces import AdoptRefused, adopt_remote

    url = private_repo_url(account, PERSONAL_REPO_NAME)
    local = default_board(PERSONAL_BOARD_ID)
    if url is None or local is None:
        return None
    root = Path(str(record["path"]))
    branch = str(record.get("default_branch") or "main")
    target = root.with_name(root.name + "-remote")
    shutil.rmtree(target, ignore_errors=True)  # a clone an earlier refused press left
    target.mkdir(parents=True)
    run_git(["init", "-q", "-b", branch], repo=target, timeout=60)
    try:
        adopt_remote(target, url, branch=branch)
    except AdoptRefused:
        shutil.rmtree(target, ignore_errors=True)
        return None
    # MUTATION: drop this check and test_a_second_machine_never_joins_a_repository_that_is_not_a_personal_brain
    # reddens: an unrelated private repository of that name is taken as the brain.
    if not all(note.is_file() for note in _skeleton_notes(target)):
        shutil.rmtree(target, ignore_errors=True)
        return None
    joined = {**record, "path": str(target), "remote_url": url, "promoted_at": issued_at,
              "remote_owner": account.login, "promote_refused": None, "left_remote": None,
              "joined_from": str(root), "joined_at": issued_at}
    _write_binding(PERSONAL_BOARD_ID, joined)
    try:
        commit = _append_rows(default_board(PERSONAL_BOARD_ID), local, PERSONAL_BOARD_ID)
    except WorkRefused:
        _write_binding(PERSONAL_BOARD_ID, record)
        shutil.rmtree(target, ignore_errors=True)
        raise
    _write_binding(PERSONAL_BOARD_ID, {**joined, "fold_commit": commit})
    receipts.emit("work.brain_joined", workspace_id=PERSONAL_BOARD_ID, url=url, rows=len(board_rows(local)),
                  commit=commit)
    return url


def _skeleton_notes(root: Path) -> list[Path]:
    return [root / BRAIN_FOLDER / "TODO.md", root / QUEUE_DIR / QUEUE_NOTE]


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

    from agent_runtime.workspaces import connected_github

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
    root = Path(str(record["path"]))
    if (root / ".git").exists():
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
    _write_binding(workspace_id, {**record, "remote_url": None, "declaration": None, "promoted_at": None,
                                  "remote_owner": None, "promote_refused": None,
                                  "left_remote": {"url": url, "at": at}})
    return url


def ensure_default_brain(workspace_id: str, *, issued_at: str) -> Board:
    """The workspace's own brain, created when it has none — whatever repo brains its slots bind
    (RT-WORK-WORKSPACE-BRAIN-KEPT). Idempotent: a live binding returns its board."""

    root = paths.default_brain_dir(workspace_id)
    record = read_binding(workspace_id)
    if record is not None:
        _settle_pending(workspace_id, record, issued_at)
    adopted = _adopt_declared_brain(workspace_id, root, issued_at) or _fold_local_brain(workspace_id, issued_at)
    if adopted is not None:
        return adopted
    record = read_binding(workspace_id)
    if record is not None and (root / ".git").exists():
        return _default(workspace_id)
    machine = this_machine()
    root.mkdir(parents=True, exist_ok=True)
    skeleton(root)
    _commit_skeleton(root, workspace_id, machine)
    _write_binding(workspace_id, {"slot": DEFAULT_BRAIN_SLOT, "path": str(root), "brain_dir": QUEUE_DIR,
                                  "default_branch": "main", "created_at": issued_at, "machine": machine,
                                  "remote_url": None})
    return _default(workspace_id)


def _default(workspace_id: str) -> Board:
    """The live default board, or — once promoted and declared — the declared slot ``brain`` bound here."""

    board = default_board(workspace_id) or next(
        (found for found in declared_boards(workspace_id)
         if found.slot == DEFAULT_BRAIN_SLOT and has_brain_here(found)), None)
    if board is None:
        raise WorkRefused(Reason.NO_BRAIN, "the default brain's binding did not read back")
    return board
