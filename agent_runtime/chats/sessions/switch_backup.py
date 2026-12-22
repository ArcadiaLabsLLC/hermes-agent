"""The one copy of a namespace's chats, agent records and goals made before the first old chat is settled for the
session authority, so a person can go back to the engine they came from.

:func:`backup_chats_once` makes ``<hermes root>/backups/chat-backup-before-switch``: every profile's and the chat head's
stores (a goal is a row of its chat's store) and the agents' records, each at its place under the root, and
``manifest.json`` naming them, written last. No manifest means no backup. It is never overwritten, and nothing here
deletes it: that is the owner's word. A running turn does not hold it up; the records are copied before the stores, so
no copied record names a chat the copied stores lack. ``hermes backup`` leaves the ``backups`` folder out of its archive.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import HarnessLockUnavailable, hold_file_lock

__layer__ = "stores"
__all__ = ["ChatNotAdopted", "backup_chats_once"]

FOLDER = Path("backups") / "chat-backup-before-switch"
MANIFEST = "manifest.json"

_STORES = ("state.db", "projects.db", "discussion_attempts.db")
_RECORDS = ("persona_instances", "agents")

#: How long a second caller waits for the first one's backup.
_WAIT_S = 10.0
#: What a copy may need beyond the sizes read before it.
_SPARE_BYTES = 32 << 20


class ChatNotAdopted(RuntimeError):
    """An old chat was not settled; its own store stands as it was. ``reason``: ``session_owner_off`` (this install's
    chats still run on the old engine), ``chat_move_failed``, ``chat_diverged``, ``chat_unreadable`` or
    ``agent_unreadable`` (nobody can say whose it is: the chat's or its agent's record does not read, or its agent's is
    gone), and for the backup that comes first ``backup_busy`` (another caller is making it), ``backup_no_space``
    (``facts``: bytes ``needed`` and ``free``) or ``backup_failed``."""

    def __init__(self, reason: str, detail: str = "", **facts: int) -> None:
        super().__init__(": ".join(part for part in (reason, detail) if part))
        self.reason, self.detail, self.facts = reason, detail, facts


def backup_chats_once(home: Path) -> None:
    """Return once the namespace that profile *home* belongs to has its whole, verified backup, made here when there
    is none; else raise :class:`ChatNotAdopted` with a ``backup_*`` reason, leaving nothing behind."""

    from hermes_constants import get_default_hermes_root

    root = Path(get_default_hermes_root(home=home))
    folder = root / FOLDER
    if (folder / MANIFEST).is_file():
        return
    try:
        folder.parent.mkdir(mode=0o700, exist_ok=True)
        with hold_file_lock(folder.with_name(f"{folder.name}.lock"), timeout_seconds=_WAIT_S):
            if not (folder / MANIFEST).is_file():
                _make(root, folder)
    except HarnessLockUnavailable as busy:
        raise ChatNotAdopted("backup_busy") from busy
    except OSError as exc:
        raise ChatNotAdopted("backup_failed", type(exc).__name__) from exc


def _make(root: Path, folder: Path) -> None:
    records, stores = _files_to_copy(root)
    partial = folder.with_name(f"{folder.name}.partial")
    for unfinished in (partial, folder):  # one a killed process left; a folder with no manifest is no backup
        if unfinished.exists():
            shutil.rmtree(unfinished)
    sizes = [_size(path) for path in (*records.values(), *stores.values())]
    needed, free = sum(sizes) + _SPARE_BYTES, shutil.disk_usage(folder.parent).free
    if free < needed:
        raise ChatNotAdopted("backup_no_space", needed=needed, free=free)
    partial.mkdir(mode=0o700)
    try:
        files = [_copy_record(source, partial, name) for name, source in records.items() if source.is_file()]
        files += [_copy_store(source, partial, name) for name, source in stores.items()]
        _write(partial / MANIFEST, json.dumps({
            "format": 1, "made_at": datetime.now(UTC).isoformat(timespec="seconds"), "hermes_commit": _commit(),
            "turn_was_running": _turn_running(), "files": files}, indent=1).encode())
        os.replace(partial, folder)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise


def _files_to_copy(root: Path) -> tuple[dict[str, Path], dict[str, Path]]:
    """``(records, stores)`` to copy, each by its place under *root*."""

    from agent_runtime.chats.sessions import chat_session_db
    from agent_runtime.install_roots import roots
    from hermes_cli.profiles import get_profile_dir, list_profile_names

    runtime = roots.store_root()
    records = {f"agent-runtime/{path.relative_to(runtime).as_posix()}": path
               for name in _RECORDS for path in sorted((runtime / name).rglob("*")) if path.is_file()}
    homes = {home.resolve(): home for home in (root, chat_session_db.chat_session_db_path().parent,
                                               *(get_profile_dir(name) for name in list_profile_names()))}
    stores = {_path_in_backup(root, home / name): home / name
              for home in homes.values() for name in _STORES if (home / name).is_file()}
    return records, stores


def _path_in_backup(root: Path, path: Path) -> str:
    resolved = path.resolve()
    if resolved.is_relative_to(root.resolve()):
        return resolved.relative_to(root.resolve()).as_posix()
    return f"elsewhere/{hashlib.sha256(str(resolved.parent).encode()).hexdigest()[:12]}/{path.name}"


def _size(path: Path) -> int:
    return sum(part.stat().st_size for part in (path, path.with_name(f"{path.name}-wal")) if part.is_file())


def _copy_record(source: Path, partial: Path, name: str) -> dict[str, Any]:
    target = _parent_made(partial, name)
    _write(target, source.read_bytes())
    return {"path": name, **_facts(target)}


def _copy_store(source: Path, partial: Path, name: str) -> dict[str, Any]:
    """A copy by SQLite's own backup call, opened and checked: a cut one can open empty and still pass the check, so
    a chat store's rows are counted too, before the copy and in it."""

    from persistence_assembly import open_store_admin

    target, chats = _parent_made(partial, name), source.name == "state.db"
    live = open_store_admin(source)
    before = live.session_row_counts() if chats else (0, 0)
    if before is None or not live.backup_to(target):
        raise ChatNotAdopted("backup_failed", f"{name} was not copied")
    copy = open_store_admin(target)
    answer, held = copy.integrity_check(), copy.session_row_counts() if chats else (0, 0)
    # MUTATION: skip the count and test_a_backup_that_is_not_whole_settles_nothing settles over an empty copy.
    if answer != "ok" or held is None or held[0] < before[0] or held[1] < before[1]:
        raise ChatNotAdopted("backup_failed", f"{name} did not verify")
    for sidecar in ("-wal", "-shm", "-journal"):  # the check's own; the copy is one whole file
        target.with_name(target.name + sidecar).unlink(missing_ok=True)
    target.chmod(0o600)
    return {"path": name, **_facts(target), "integrity_check": answer,
            **({"chats": held[0], "messages": held[1]} if chats else {})}


def _parent_made(partial: Path, name: str) -> Path:
    target = partial / name
    for folder in reversed([part for part in target.parents if part.is_relative_to(partial)]):
        folder.mkdir(mode=0o700, exist_ok=True)
    return target


def _write(target: Path, data: bytes) -> None:
    with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def _facts(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return {"size": path.stat().st_size, "sha256": hashlib.file_digest(handle, "sha256").hexdigest()}


def _commit() -> str | None:
    from hermes_cli.version_info import get_code_identity

    return get_code_identity().get("sha")


def _turn_running() -> bool:
    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    return any(store.turn_in_flight(instance) for instance in store.list_all())
