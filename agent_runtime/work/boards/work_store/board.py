"""A workspace's todo boards: one per live repo slot, read from the slot's checkout (plan §2, §6.1).

A board is a slot plus where its brain's queue notes live. The rows are read straight from the
``type: queue`` notes under ``<read root>/<brain dir>/``; nothing is copied. A board is keyed by its
slot (the workspace absorbed Projects, RT-WS-ABSORB-RETIRE-PROJECT) and a task by its board and
ID, so two repos may each carry an ``RT-A``. ``read_roots`` lets W2 point a board at
hermes's own worktree of the slot (§5 steps 1–3) instead of the operator's checkout.

The default brain is NOT a declared slot (owner ruling 2026-10-18, ``RT-WORK-DEFAULT-BRAIN-REALM``):
it is a machine-local binding, ``<work_workspace_dir(ws)>/default_brain.json``, listed as slot
``brain`` — the workspace's own brain, kept beside every bound repo brain (RT-WORK-WORKSPACE-BRAIN-KEPT;
a ``retired_into`` an older build wrote is no longer read). Promotion (``brain_promotion.promote_default_brain``, p10-work §2.5) writes
``remote_url`` and a ``declaration``: while it is ``pending`` (a server-bound realm; the Launcher's next
credentialed ``slots.declare`` carries the entry) the default board is listed with its remote
(``local=False``: the writer fetches and pushes); once ``declared`` the declared slot ``brain`` lists it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import path_here
from agent_runtime.work.locations import work_workspace_dir
from agent_runtime.workspaces import bound_path
from agent_runtime.work.boards.work_store.grammar import ARCHIVE_DIR, Row, Status, is_queue, is_queue_archive, parse_note
from agent_runtime.work.boards.work_store.queue_notes import note_paths
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

#: The personal board's reserved Work id (RT-GENERAL-TODO-G1, plan ``general-todo-2026-10-25.md`` §2.2):
#: one per operator per namespace, a machine-local default brain under ``work/personal/`` that never
#: gets a remote and is never a realm workspace (realm workspace ids are ``ws_*``).
PERSONAL_BOARD_ID = "personal"

__layer__ = "stores"
__all__ = [
    "BINDING_FILE",
    "DEFAULT_BRAIN_QUEUE_DIR",
    "DEFAULT_BRAIN_SLOT",
    "PERSONAL_BOARD_ID",
    "Board",
    "RowTargets",
    "archive_notes",
    "workspace_ids",
    "binding_path",
    "board_rows",
    "brain_dir_of",
    "declaration_state",
    "declared_boards",
    "default_board",
    "has_brain_here",
    "ids_in_brain",
    "notes",
    "pick",
    "preferred",
    "read_binding",
    "rows",
    "workspace_boards",
]

#: The slot name the machine-local default brain is listed under (§4, ruling 2026-10-18).
DEFAULT_BRAIN_SLOT = "brain"
DEFAULT_BRAIN_QUEUE_DIR = "Work_Brain/20 — Active Initiatives"
BINDING_FILE = "default_brain.json"
_BRAIN_GLOBS = ("*_Brain/20 — Active Initiatives", "*_brain/20 — Active Initiatives")


@dataclass(frozen=True)
class Board:
    workspace_id: str
    slot: str
    read_root: Path | None
    brain_dir: str | None
    default_branch: str
    clone_url: str | None
    local: bool
    bound_here: bool
    is_default: bool
    #: The checkout git runs against: the slot's bound path, or the default brain's directory.
    checkout: Path | None = None
    #: The slot is the workspace's default board (its ``boards`` category,
    #: ``workspace_categories.default_board_slot``): listed first, where a slot-less start and the
    #: default brain's move land.
    board_default: bool = False

    @property
    def key(self) -> str:
        """The board's key: its slot name (one workspace, one slot document)."""

        return self.slot


def brain_dir_of(root: Path | None, slot: dict[str, Any]) -> str | None:
    """The slot's queue directory, relative and posix: the pinned ``context.brain_dir`` first, else discovered."""

    pinned = (slot.get("context") or {}).get("brain_dir")
    if isinstance(pinned, str) and pinned:
        return pinned
    if root is None or not root.is_dir():
        return None
    found = [match for pattern in _BRAIN_GLOBS for match in sorted(root.glob(pattern)) if match.is_dir()]
    return found[0].relative_to(root).as_posix() if found else None


def _slot_board(workspace_id: str, name: str, slot: dict[str, Any], read_roots: Mapping[str, Path],
                board_default: bool = False) -> Board:
    repo = slot.get("repo") or {}
    path = bound_path(name, workspace_id=workspace_id)
    bound_here = bool(path and path.is_dir())
    read_root = read_roots.get(name) or (path if bound_here else None)
    local = repo.get("local") is True
    return Board(
        workspace_id=workspace_id,
        slot=name,
        read_root=read_root,
        brain_dir=brain_dir_of(read_root, slot),
        default_branch=str(repo.get("default_branch") or "main"),
        clone_url=repo.get("clone_url") or None,
        local=local,
        bound_here=bound_here,
        is_default=False,
        checkout=path if bound_here else None,
        board_default=board_default,
    )


def declared_boards(workspace_id: str, *, read_roots: Mapping[str, Path] | None = None) -> list[Board]:
    """One board per live DECLARED slot of the workspace's slot document, sorted by name, bound here or not
    (an unbound one is never read)."""

    from agent_runtime.workspaces import default_board_slot
    from agent_runtime.workspaces import live_slots, load_document

    document = load_document(workspace_id)
    default = default_board_slot(document)
    return [_slot_board(workspace_id, name, declaration, read_roots or {}, name == default)
            for name, declaration in sorted(live_slots(document).items())]


def preferred(found: list[Board]) -> list[Board]:
    """``found`` with the workspace's default board first (its ``boards`` category), the rest in name order."""

    return sorted(found, key=lambda board: not board.board_default)


def pick(found: list[Board], slot: Any) -> Board | None:
    """The board a caller names by ``slot``, or None."""

    name = str(slot)
    return next((board for board in found if board.slot == name), None)


def binding_path(workspace_id: str) -> Path:
    return work_workspace_dir(workspace_id) / BINDING_FILE


def read_binding(workspace_id: str) -> dict[str, Any] | None:
    """The machine-local default-brain record, or None when there is none (or it is unreadable)."""

    try:
        record = json.loads(binding_path(workspace_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not record.get("path"):
        return None
    # MUTATION: answer it as written and test_a_moved_account_goes_on's board is the old folder's.
    return {**record, "path": path_here(str(record["path"]))}


def default_board(workspace_id: str, *, read_roots: Mapping[str, Path] | None = None) -> Board | None:
    """The workspace brain's board while its binding is live (not yet declared as slot ``brain``)."""

    record = read_binding(workspace_id)
    if record is None or declaration_state(record) == "declared":
        return None
    root = Path(str(record["path"]))
    if not (root / ".git").exists():
        return None
    return Board(
        workspace_id=workspace_id,
        slot=DEFAULT_BRAIN_SLOT,
        read_root=(read_roots or {}).get(DEFAULT_BRAIN_SLOT) or root,
        brain_dir=str(record.get("brain_dir") or DEFAULT_BRAIN_QUEUE_DIR),
        default_branch=str(record.get("default_branch") or "main"),
        clone_url=record.get("remote_url") or None,
        local=not record.get("remote_url"),
        bound_here=True,
        is_default=True,
        checkout=root,
    )


def declaration_state(record: Mapping[str, Any] | None) -> str | None:
    """The promoted default brain's slot declaration: ``declared`` / ``pending``, or None before promotion."""

    declaration = (record or {}).get("declaration")
    return str(declaration.get("state")) if isinstance(declaration, Mapping) and declaration.get("state") else None


def let_go_of(record: Mapping[str, Any] | None, url: str | None) -> bool:
    """This machine let go of the repository at ``url`` (``brain_remote.detach_left_remote``) and was not let in to
    its realm again since: nothing lists it as a board, joins it or sends to it."""

    from agent_runtime.workspaces import normalize_remote

    left = ((record or {}).get("left_remote") or {}).get("url")
    # MUTATION: compare as written and test_a_leave_keeps_new_work_here_and_a_second_call_finishes_it reddens.
    return bool(left and url and not (record or {}).get("remote_url")
                and normalize_remote(left) == normalize_remote(url))


def workspace_boards(workspace_id: str, *, read_roots: Mapping[str, Path] | None = None) -> list[Board]:
    """The declared boards, then the default brain's while its binding is live. The slot that declares a repository
    this machine let go of (``brain_remote.detach_left_remote``) is no board here."""

    record = read_binding(workspace_id)
    # MUTATION: list it and test_a_leave_keeps_new_work_here_and_a_second_call_finishes_it reads two boards.
    found = [board for board in declared_boards(workspace_id, read_roots=read_roots)
             if board.slot != DEFAULT_BRAIN_SLOT or not let_go_of(record, board.clone_url)]
    default = default_board(workspace_id, read_roots=read_roots)
    if default is None:
        return found
    # The realm's default was a Project (``brain_remote.retire_left_slot``): new tasks land on the workspace's own.
    own = "boards" in ((record or {}).get("left_document") or {}) and not any(board.board_default for board in found)
    return [*found, replace(default, board_default=own)]


def notes(board: Board) -> list[Path]:
    """The board's ``type: queue`` notes, sorted; none when it has no read root or no brain."""

    if board.read_root is None or board.brain_dir is None:
        return []
    directory = board.read_root / board.brain_dir
    return [path for path in note_paths(directory) if is_queue(path.read_text(encoding="utf-8"))]


def board_rows(board: Board) -> list[Row]:
    """Every row of the board's queue notes, keyed by its board (slot) and the note's path under the read root."""

    root = board.read_root or Path()
    return [
        row
        for path in notes(board)
        for row in parse_note(path.read_text(encoding="utf-8"), slot=board.slot, note=path.relative_to(root).as_posix())
    ]


class RowTargets:
    """Resolve against all live rows, before filtering for a note, claim or status.

    IDs are unique per slot. Even two identical refs in one note are ambiguous.
    A note pins an identity, never a way to pick one of several matches.
    """

    def __init__(self, rows: Iterable[Row]) -> None:
        self._rows: dict[tuple[str, str], list[Row]] = {}
        for row in rows:
            self._rows.setdefault((row.ref.slot, row.ref.id), []).append(row)

    def resolve(self, slot: str, task_id: str, *, note: str | None = None) -> Row | None:
        matches = self._rows.get((slot, task_id))
        if not matches:
            return None
        if len(matches) != 1:
            raise WorkRefused(Reason.ROW_CHANGED, f"duplicate task ID {task_id} in slot {slot}")
        row = matches[0]
        if note is not None and row.ref.note != note:
            raise WorkRefused(Reason.ROW_CHANGED, f"task {task_id} in slot {slot} is in a different note")
        return row


def archive_notes(board: Board) -> list[Path]:
    """Declared monthly archives of this exact board, newest first. No live-note scan."""
    if board.read_root is None or board.brain_dir is None:
        return []
    directory = (board.read_root / board.brain_dir).parent / ARCHIVE_DIR
    return [path for path in reversed(note_paths(directory))
            if is_queue_archive(path.read_text(encoding="utf-8"))]


def rows(
    workspace_id: str,
    *,
    status: Status | None = None,
    slot: str | None = None,
    assignee: str | None = None,
    read_roots: Mapping[str, Path] | None = None,
) -> list[Row]:
    """Every row on the workspace's boards, filtered by status, slot and assignee token."""

    found = [row for board in workspace_boards(workspace_id, read_roots=read_roots)
             if slot is None or board.slot == slot
             for row in board_rows(board)]
    return [
        row for row in found
        if (status is None or row.status is status)
        and (assignee is None or (row.assignee is not None and row.assignee.token == assignee))
    ]


def ids_in_brain(board: Board) -> set[str]:
    """Every row ID across the board's queue notes (an ID is unique within a brain)."""

    return {row.ref.id for row in board_rows(board) if row.ref.id}


def has_brain_here(board: Board) -> bool:
    """The board is bound here and its brain directory exists in what it reads."""

    return bool(board.bound_here and board.read_root and board.brain_dir and (board.read_root / board.brain_dir).is_dir())


def workspace_ids():
    """Every workspace that owns Work here: each office workspace and the default one, sorted."""

    from agent_runtime.workspaces import DEFAULT_WORKSPACE_ID
    from agent_runtime.office import OfficeStore

    return sorted({*OfficeStore().list_workspaces(), DEFAULT_WORKSPACE_ID})
