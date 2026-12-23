"""Undo an action Lens took (row ``RT-LENS-UNDO-ACTION``, manual
``docs/agent-runtime-harness/lens.md#act-proposals-and-undo``): the receipt carries the undo handle.

A file write an ``act`` turn is allowed to make is undoable only when Lens holds its BEFORE image: the gate
(``act.ActTurn.decide``) reads the target file before the call runs (:func:`capture`) — the bytes, or that
it did not exist — and the receipt's ``undo_handle`` names it (``{kind: file, path, existed}``). A write
whose before image cannot be read (no ``path`` argument, as ``apply_patch``; a container or remote path; a
file over :data:`MAXIMUM_UNDO_BYTES`; a directory) is "cannot be undone", so it goes to the owner as a
proposal.

Why Lens keeps its own image and not the turn's checkpoints (``operator_undo.py``), as the design first
said — read in code 2026-11-14: the runtime checkpoints a write only for a top-level ``write_file`` /
``patch`` and only when the agent's checkpoint manager is enabled (``agent/tool_executor.py``), while a
Lens turn's file tools are deferred and reach the gate through the ``tool_call`` bridge, which is never
checkpointed. An image Lens takes itself exists for every call it lets run.

Realm writes: no tool in the mutating set (``read_only``'s block list) writes a realm, so none can be an
act action today; one added later is not in :data:`act.UNDOABLE_TOOLS` and so stays "cannot be undone".

:func:`undo` refuses with ``action_file_changed`` when the file is not as the action left it: what a person
or a later action wrote there since is never taken back with it. Otherwise it restores the image (writes the
bytes back, or removes a file the action created), writes an
undo receipt (``tool: undo``, ``decided_by: owner``, ``result: ran | failed``) and marks the action
``undone_by`` it. ``runtime.lens.undo {action_id}`` is its door.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING, Any

from agent_runtime.install_roots import path_here

from .store_values import LensStoreError, StoreRefusal
from .store_actions import ActionResult, action, arguments_digest, new_action_id

if TYPE_CHECKING:
    from .store import LensStore

__layer__ = "stores"

logger = logging.getLogger(__name__)

#: A file larger than this is not imaged, so a write to it cannot be undone (it goes to the owner).
MAXIMUM_UNDO_BYTES = 1024 * 1024
UNDO_TOOL = "undo"
WHY_UNDO = "undo"

_TABLES = """
CREATE TABLE IF NOT EXISTS lens_action_undo (
  action_id TEXT PRIMARY KEY, path TEXT NOT NULL, existed INTEGER NOT NULL, content BLOB);
"""


class BeforeImage:
    """A file's state before an action wrote it."""

    def __init__(self, path: str, existed: bool, content: bytes | None) -> None:
        self.path, self.existed, self.content = path, existed, content

    def handle(self) -> dict[str, Any]:
        return {"kind": "file", "path": self.path, "existed": self.existed}


def add_undo_tables(conn: Any) -> None:
    conn.executescript(_TABLES)


def host_path(arguments: Any, task_id: str | None) -> Path | None:
    """The host file a file tool's ``path`` argument names, resolved as the file tools resolve it; None
    when there is no ``path`` or it is not on this host (a container or remote path)."""

    raw = arguments.get("path") if isinstance(arguments, dict) else None
    if not isinstance(raw, str) or not raw:
        return None
    from agent_runtime.upstream_doors import file_tool_path_for_task

    path = file_tool_path_for_task(raw, task_id or "default")
    return path if isinstance(path, Path) else None


def file_digest(path: Path) -> str | None:
    """sha256 of a regular file of at most :data:`MAXIMUM_UNDO_BYTES`, else None."""

    import hashlib

    try:
        if not path.is_file() or path.stat().st_size > MAXIMUM_UNDO_BYTES:
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def capture(arguments: Any, task_id: str | None) -> BeforeImage | None:
    """The target file's before image, or None when it cannot be taken (the write cannot be undone)."""

    raw = arguments.get("path") if isinstance(arguments, dict) else None
    try:
        path = host_path(arguments, task_id)
        if path is None:
            return None
        if not path.exists():
            return BeforeImage(str(path), False, None)
        if not path.is_file() or path.stat().st_size > MAXIMUM_UNDO_BYTES:
            return None
        return BeforeImage(str(path), True, path.read_bytes())
    except Exception:  # an image that cannot be read means no undo, never a guess
        logger.debug("lens undo: no before image for %r", raw, exc_info=True)
        return None


def keep_image(store: LensStore, action_id: str, image: BeforeImage) -> None:
    store.principal.require_operator()
    with store.connection() as conn:
        conn.execute("INSERT OR REPLACE INTO lens_action_undo (action_id, path, existed, content) VALUES (?, ?, ?, ?)",
                     (action_id, image.path, 1 if image.existed else 0, image.content))


def _as_the_action_left_it(conn: Any, action_id: str, path: Path) -> bool:
    """Whether the file still holds what the action wrote (its receipt's after digest). A file edited,
    deleted or written by a later action since, or one whose digest was never taken, is not."""

    [after] = conn.execute("SELECT after_digest FROM lens_actions WHERE action_id = ?", (action_id,)).fetchone()
    return after is not None and file_digest(path) == after


def undo(store: LensStore, action_id: str, *, now_ms: int) -> dict[str, Any]:
    """Restore ``action_id``'s before image once; ``{action, receipt}``."""

    receipt_id = new_action_id()
    with store.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        found = action(store, action_id, conn=conn)
        if found is None:
            raise LensStoreError(StoreRefusal.ACTION_NOT_FOUND)
        claimed = conn.execute(
            "UPDATE lens_actions SET undone_by = ? WHERE action_id = ? AND monitor_id = ? AND undone_by IS NULL",
            (receipt_id, action_id, found["monitor_id"])).rowcount
        if not claimed:
            raise LensStoreError(StoreRefusal.ACTION_ALREADY_UNDONE)
        image = conn.execute("SELECT path, existed, content FROM lens_action_undo WHERE action_id = ?",
                             (action_id,)).fetchone()
        if image is None or found["result"] != ActionResult.RAN:
            raise LensStoreError(StoreRefusal.ACTION_CANNOT_BE_UNDONE)
        path, existed, content = Path(path_here(image[0])), bool(image[1]), image[2]
        if not _as_the_action_left_it(conn, action_id, path):
            raise LensStoreError(StoreRefusal.ACTION_FILE_CHANGED)
        # Commit the claim and its running receipt together before touching the filesystem. If the
        # process dies mid-restore, the next caller cannot replay an effect of unknown outcome.
        conn.execute(
            "INSERT INTO lens_actions (action_id, episode_id, monitor_id, turn_id, tool, arguments_digest, "
            "decided_by, result, why, undoable, created_ms) VALUES (?, ?, ?, ?, ?, ?, 'owner', ?, ?, 0, ?)",
            (receipt_id, found["episode_id"], found["monitor_id"], found["turn_id"], UNDO_TOOL,
             arguments_digest({"action_id": action_id}), ActionResult.RUNNING, WHY_UNDO, now_ms))
    try:
        if existed:
            path.parent.mkdir(parents=True, exist_ok=True)
            staging = NamedTemporaryFile(dir=path.parent, prefix=".lens-undo-", delete=False)
            try:
                with staging:
                    staging.write(content or b"")
                os.replace(staging.name, path)
            except OSError:
                Path(staging.name).unlink(missing_ok=True)
                raise
        else:
            path.unlink(missing_ok=True)
        result = ActionResult.RAN
    except OSError:
        logger.warning("lens undo of %s failed", action_id, exc_info=True)
        result = ActionResult.FAILED
    with store.connection() as conn:
        conn.execute("UPDATE lens_actions SET result = ?, finished_ms = ? WHERE action_id = ?",
                     (result, now_ms, receipt_id))
        if result == ActionResult.FAILED:
            conn.execute("UPDATE lens_actions SET undone_by = NULL WHERE action_id = ? AND undone_by = ?",
                         (action_id, receipt_id))
    store.announce_change("action", found["monitor_id"])
    return {"action": dict(found, undone_by=receipt_id if result == ActionResult.RAN else None),
            "receipt": action(store, receipt_id)}
