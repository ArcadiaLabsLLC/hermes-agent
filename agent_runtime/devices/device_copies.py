"""The copies this computer keeps of the agents and chats that live on its owner's phones.

A phone sends each agent and each chat as one file; this computer stores them under the hash of what is in them, in
``<namespace>/backups/devices/<copy id>/``. The copy's id is made here from the phone's account device id, and nothing
the phone sends is ever part of a path. What the files are is said by one more file, the list: ``{"format": 1,
"items": [{"key", "kind", "sha256", "size", "title"?}], "removed": [key]}``. :func:`finish` makes a list the copy's own
once every file it names is whole here; until then the list before it, and all its files, stay as they were.

A copy never shrinks because something is missing on the phone, whose store may be empty or damaged: a key of the last
list may be left out only when ``removed`` names it. A damaged phone can also keep every key and send emptied chats, so
a file less than half its old size counts as lost too, and when more than half would be lost the phone's person is asked
first (``would_shrink``); the pictures and files of the chats count for nothing there, being many and going only with
their chats. Nothing is deleted by age. The copy is plain files, readable by whoever can read this computer's
own chats, and it goes with the namespace. ``hermes backup`` leaves the ``backups`` folder out.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
from collections import Counter
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, HarnessLockUnavailable, Refusal, hold_file_lock

__layer__ = "stores"
__all__ = ["COPY_PIECE_BYTES", "MAX_COPY_BYTES", "MAX_FILE_BYTES", "OWN_PACK", "PACK_SPARE_BYTES", "DeviceCopyRefused", "clear_pack", "delete_copy", "finish_copy", "list_copies",
           "pack_items", "pack_note", "put_file", "put_piece", "put_sources", "read_pack_piece", "read_piece", "write_pack_note"]

FOLDER = Path("backups") / "devices"
#: One piece on the wire: with base64 and its frame it stays under the 1 MiB a request may hold.
COPY_PIECE_BYTES = 512 * 1024
MAX_FILE_BYTES = 64 << 20
MAX_LIST_BYTES = 8 << 20
MAX_FILES = 10_000
MAX_COPY_BYTES = 4 << 30
#: A file that was no larger than this may shrink freely.
SMALL_BYTES = 1024
#: What a copy always leaves free on this computer's disk.
SPARE_BYTES = 1 << 30
#: What a device's own pack leaves free on it.
PACK_SPARE_BYTES = 128 << 20
#: Whose folder holds what this very device packs to send, or is given back: never a copy, so never listed.
OWN_PACK = "own-pack"
KINDS = ("agent", "workspace", "skill", "chat", "media")

_HASH = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[0-9a-f]{32}")
_WAIT_S = 10.0


class DeviceCopyRefused(Refusal):
    """``reason`` is a word of this module; ``data`` holds only counts and sizes."""

    wire_codes = {"copy_busy": ERR_HANDLER_FAILED, "copy_unreadable": ERR_HANDLER_FAILED, "disk_full": ERR_HANDLER_FAILED}

    def __init__(self, reason: str, detail: str = "", **data: Any) -> None:
        super().__init__(detail or reason)
        self.reason, self.detail, self.data = reason, detail or None, data


def _root() -> Path:
    from hermes_constants import get_default_hermes_root

    return Path(get_default_hermes_root())


def _copy_id(account_device_id: str) -> str:
    return hashlib.sha256(f"device-copy\0{account_device_id}".encode()).hexdigest()[:32]


def _is_folder(path: Path) -> bool:
    """Whether *path* is a folder of its own; a link in its place is refused, wherever it leads."""

    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    # MUTATION: use ``stat`` and test_a_link_in_the_copys_place_is_never_followed writes through it.
    if not stat.S_ISDIR(mode) or getattr(path, "is_junction", lambda: False)():
        raise DeviceCopyRefused("copy_unreadable", "the copy's folder is not a folder")
    return True


def _folder(copy_id: str, *, make: bool = False) -> Path | None:
    """The copy's folder, ``None`` when there is none."""

    if not isinstance(copy_id, str) or not _ID.fullmatch(copy_id):
        raise DeviceCopyRefused("invalid_copy", "copy_id")
    path = _root()
    for part in (*FOLDER.parts, copy_id, "files"):
        path = path / part
        if not _is_folder(path):
            if not make:
                return None
            path.mkdir(mode=0o700, exist_ok=True)
    return path.parent


@contextmanager
def _copy_held(copy_id: str) -> Iterator[None]:
    path = _root()
    for part in FOLDER.parts:
        path = path / part
        if not _is_folder(path):
            path.mkdir(mode=0o700, exist_ok=True)
    try:
        with hold_file_lock(path / f"{copy_id}.lock", timeout_seconds=_WAIT_S):
            yield
    except HarnessLockUnavailable as busy:
        raise DeviceCopyRefused("copy_busy", retryable=True) from busy


def _open(path: Path, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0), 0o600)


def _file_size(path: Path) -> int | None:
    try:
        found = path.lstat()
    except FileNotFoundError:
        return None
    return found.st_size if stat.S_ISREG(found.st_mode) else None


def _hash(value: Any) -> str:
    if not isinstance(value, str) or not _HASH.fullmatch(value):
        raise DeviceCopyRefused("invalid_file", "sha256")
    return value


def _number(value: Any, name: str, most: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= most:
        raise DeviceCopyRefused("invalid_file", name, most=most)
    return value


def _write_whole(path: Path, data: bytes) -> None:
    fresh = path.with_name(f"{path.name}.new")
    fresh.unlink(missing_ok=True)
    with open(_open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(fresh, path)


def _finished_note(folder: Path) -> dict[str, Any] | None:
    """What this computer noted of the copy; ``None`` while no list was ever finished."""

    path = folder / "copy.json"
    if _file_size(path) is None:
        return None
    try:
        with open(_open(path, os.O_RDONLY), "rb") as handle:
            record = json.loads(handle.read())
        _hash(record["list"])
        return record
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DeviceCopyRefused("copy_unreadable", type(exc).__name__) from exc


def _items(folder: Path, list_hash: str) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """``(key -> item, the keys said to be removed)`` of a list that is whole here."""

    path = folder / "files" / list_hash
    if (_file_size(path) or 0) > MAX_LIST_BYTES:
        raise DeviceCopyRefused("invalid_list", "size")
    try:
        with open(_open(path, os.O_RDONLY), "rb") as handle:
            data = handle.read()
        if hashlib.sha256(data).hexdigest() != list_hash:
            raise ValueError("hash")
        said = json.loads(data)
        if said["format"] != 1 or len(said["items"]) > MAX_FILES:
            raise ValueError("format")
        items, removed = {}, set(said.get("removed") or ())
        for item in said["items"]:
            key, title = item["key"], item.get("title") or ""
            if not (isinstance(key, str) and 0 < len(key) <= 200 and key not in items and item["kind"] in KINDS
                    and isinstance(title, str) and len(title) <= 300):
                raise ValueError("item")
            items[key] = {"key": key, "kind": item["kind"], "title": title, "sha256": _hash(item["sha256"]),
                          "size": _number(item["size"], "size", MAX_FILE_BYTES)}
        if not all(isinstance(key, str) for key in removed):
            raise ValueError("removed")
        return items, removed
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise DeviceCopyRefused("invalid_list", type(exc).__name__) from exc


def _last_held(folder: Path, list_hash: str) -> dict[str, dict[str, Any]]:
    """What the copy as it stands holds. Its own list was whole once: gone or damaged, nothing can say what a new list
    would lose, so the old copy stays until the person deletes it."""

    try:
        return _items(folder, list_hash)[0]
    except DeviceCopyRefused as refused:
        # MUTATION: answer {} and test_a_copy_whose_list_is_damaged_is_said_and_never_replaced loses the old copy.
        raise DeviceCopyRefused("copy_unreadable", "list") from refused


def put_piece(account_device_id: str, sha256: Any, size: Any, offset: Any, data: bytes) -> dict[str, Any]:
    """Adds *data* at *offset* of the file *sha256*. ``{"have": n}`` is how much of it is here, which is also the
    whole answer when *offset* is not where it goes on, so a phone that lost an answer asks and goes on."""

    sha256, size = _hash(sha256), _number(size, "size", MAX_FILE_BYTES)
    offset = _number(offset, "offset", size)
    if len(data) > COPY_PIECE_BYTES or offset + len(data) > size:
        raise DeviceCopyRefused("invalid_file", "data")
    copy_id = _copy_id(account_device_id)
    with _copy_held(copy_id):
        files = _folder(copy_id, make=True) / "files"
        whole, partial = files / sha256, files / f"{sha256}.partial"
        if _file_size(whole) == size:
            return {"have": size}
        if _file_size(partial) is None:
            partial.unlink(missing_ok=True)  # a link in its place is dropped, never written through
        have = _file_size(partial) or 0
        if have > size:  # begun with another size
            partial.unlink()
            have = 0
        if offset != have:
            return {"have": have}
        if have == 0:
            here = [entry.stat(follow_symlinks=False).st_size for entry in os.scandir(files)]
            if len(here) >= 2 * MAX_FILES or sum(here) + size > 2 * MAX_COPY_BYTES:
                raise DeviceCopyRefused("copy_too_big", most=MAX_COPY_BYTES)
        spare = PACK_SPARE_BYTES if account_device_id == OWN_PACK else SPARE_BYTES
        if shutil.disk_usage(files).free - (size - have) < spare:
            raise DeviceCopyRefused("disk_full", retryable=True)
        with open(_open(partial, os.O_RDWR | os.O_CREAT), "r+b") as out:
            out.seek(have)
            out.write(data)
            out.truncate()
            if have + len(data) < size:
                return {"have": have + len(data)}
            out.flush()
            os.fsync(out.fileno())
            out.seek(0)
            right = hashlib.file_digest(out, "sha256").hexdigest() == sha256
        if not right:
            partial.unlink()
            raise DeviceCopyRefused("invalid_file", "hash", have=0)
        os.replace(partial, whole)
        return {"have": size}


def finish_copy(account_device_id: str, name: str, list_sha256: Any, confirm_lost: Any = None) -> dict[str, Any]:
    """Makes the list *list_sha256* the copy's own, or answers ``{"finished": False, "missing": [...]}``, each missing
    file with how much of it is here. *confirm_lost* is the number the person was shown and said yes to."""

    list_sha256, copy_id = _hash(list_sha256), _copy_id(account_device_id)
    with _copy_held(copy_id):
        folder = _folder(copy_id, make=True)
        files = folder / "files"
        if _file_size(files / list_sha256) is None:
            return _missing(files, [list_sha256])
        items, removed = _items(folder, list_sha256)
        if sum(item["size"] for item in items.values()) > MAX_COPY_BYTES:
            raise DeviceCopyRefused("copy_too_big", most=MAX_COPY_BYTES)
        before = _finished_note(folder)
        held = _last_held(folder, before["list"]) if before else {}
        gone = held.keys() - items.keys()
        # MUTATION: count the files too and test_a_chats_many_pictures_do_not_hide_what_is_lost is not asked.
        counted = {key for key, item in held.items() if item["kind"] != "media"}
        # MUTATION: drop this and test_a_phone_that_lost_its_store_cannot_shrink_the_copy loses the chats.
        if gone - removed:
            raise DeviceCopyRefused("left_out", held=len(held), left_out=len(gone - removed))
        shrunken = [key for key in counted & items.keys()
                    if held[key]["size"] > SMALL_BYTES and 2 * items[key]["size"] < held[key]["size"]]
        lost = len(gone & counted) + len(shrunken)
        if 2 * lost > len(counted) and confirm_lost != lost:
            raise DeviceCopyRefused("would_shrink", held=len(counted), gone=len(gone & counted), shrunken=len(shrunken), lost=lost)
        wanted = {item["sha256"]: item["size"] for item in items.values()}
        if missing := [sha for sha, size in wanted.items() if _file_size(files / sha) != size]:
            return _missing(files, missing)
        kinds = Counter(item["kind"] for item in items.values())
        _write_whole(folder / "copy.json", json.dumps({
            "format": 1, "device": account_device_id, "name": name, "list": list_sha256,
            "finished_at": datetime.now(UTC).isoformat(timespec="seconds"), "bytes": sum(wanted.values()),
            "agents": kinds["agent"], "chats": kinds["chat"], "media": kinds["media"]}).encode())
        for entry in list(os.scandir(files)):
            if entry.name != list_sha256 and entry.name not in wanted:
                Path(entry.path).unlink()
        return {"finished": True, **_shown(copy_id, folder)}


def _missing(files: Path, hashes: list[str]) -> dict[str, Any]:
    return {"finished": False, "missing": [
        {"sha256": sha, "have": _file_size(files / f"{sha}.partial") or 0} for sha in hashes[:1000]]}


def _shown(copy_id: str, folder: Path) -> dict[str, Any]:
    record = _finished_note(folder) or {}
    return {"copy_id": copy_id, **{key: record.get(key) for key in (
        "name", "finished_at", "bytes", "agents", "chats", "media", "list")}}


def list_copies(account_device_id: str | None) -> list[dict[str, Any]]:
    """Every finished copy here, newest first; ``mine`` marks the one of the phone that asks."""

    base = _root() / FOLDER
    if not (_is_folder(base.parent) and _is_folder(base)):
        return []
    rows = []
    mine = _copy_id(account_device_id) if account_device_id else None
    for entry in os.scandir(base):
        if not _ID.fullmatch(entry.name):
            continue
        try:
            folder = _folder(entry.name)
            if folder is None or _finished_note(folder) is None:
                continue
            rows.append({**_shown(entry.name, folder), "mine": entry.name == mine})
        except DeviceCopyRefused as unreadable:
            rows.append({"copy_id": entry.name, "mine": entry.name == mine, "problem": unreadable.reason})
    return sorted(rows, key=lambda row: row.get("finished_at") or "", reverse=True)


def read_piece(copy_id: Any, sha256: Any, offset: Any) -> tuple[bytes, int]:
    """``(up to a piece from *offset*, the file's size)``; no *sha256* reads the copy's list."""

    folder = _folder(copy_id)
    record = _finished_note(folder) if folder else None
    if record is None:
        raise DeviceCopyRefused("copy_not_found")
    if sha256 is None and _file_size(folder / "files" / record["list"]) is None:
        raise DeviceCopyRefused("copy_unreadable", "list")
    return _piece(folder / "files" / (record["list"] if sha256 is None else _hash(sha256)), offset)


def _piece(path: Path | None, offset: Any) -> tuple[bytes, int]:
    size = _file_size(path) if path else None
    if path is None or size is None:
        raise DeviceCopyRefused("file_not_found")
    with open(_open(path, os.O_RDONLY), "rb") as handle:
        handle.seek(_number(offset, "offset", size))
        return handle.read(COPY_PIECE_BYTES), size


def put_file(data: bytes) -> str:
    """Puts a whole file into this device's own pack; its hash."""

    sha256, copy_id = hashlib.sha256(data).hexdigest(), _copy_id(OWN_PACK)
    if len(data) > MAX_FILE_BYTES:
        raise DeviceCopyRefused("copy_too_big", most=MAX_FILE_BYTES)
    with _copy_held(copy_id):
        path = _folder(copy_id, make=True) / "files" / sha256
        if _file_size(path) != len(data):
            if shutil.disk_usage(path.parent).free - len(data) < PACK_SPARE_BYTES:
                raise DeviceCopyRefused("disk_full", retryable=True)
            _write_whole(path, data)
    return sha256


def put_sources(sources: Mapping[str, str]) -> None:
    """Where files of the pack are read from as they are sent, by their hash, so that this device never holds its
    pictures twice. One that changed in between does not fit its hash, and the computer refuses it."""

    copy_id = _copy_id(OWN_PACK)
    with _copy_held(copy_id):
        _write_whole(_folder(copy_id, make=True) / "sources.json", json.dumps(sources).encode())


def read_pack_piece(sha256: Any, offset: Any) -> tuple[bytes, int]:
    """As :func:`read_piece`, of this device's own pack."""

    folder = _folder(_copy_id(OWN_PACK))
    path = folder / "files" / _hash(sha256) if folder else None
    if path is not None and _file_size(path) is None and _file_size(folder / "sources.json") is not None:
        with open(_open(folder / "sources.json", os.O_RDONLY), "rb") as handle:
            path = Path(json.loads(handle.read()).get(sha256, path))
    return _piece(path, offset)


def pack_items(list_sha256: Any) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """What :func:`finish_copy` would read of a list in this device's own pack."""

    folder = _folder(_copy_id(OWN_PACK))
    if folder is None or _file_size(folder / "files" / _hash(list_sha256)) is None:
        raise DeviceCopyRefused("file_not_found")
    return _items(folder, list_sha256)


def pack_note() -> bytes:
    """What this device's packing wrote down for its next run (:func:`write_pack_note`), empty when there is nothing."""

    folder = _folder(_copy_id(OWN_PACK))
    if folder is None or _file_size(folder / "note.json") is None:
        return b""
    with open(_open(folder / "note.json", os.O_RDONLY), "rb") as handle:
        return handle.read()


def write_pack_note(data: bytes) -> None:
    """It stays when the pack is emptied, and goes with its folder."""

    copy_id = _copy_id(OWN_PACK)
    with _copy_held(copy_id):
        _write_whole(_folder(copy_id, make=True) / "note.json", data)


def clear_pack(keep: Collection[str] = ()) -> None:
    """Empties this device's own pack but for the files *keep* names."""

    copy_id = _copy_id(OWN_PACK)
    with _copy_held(copy_id):
        folder = _folder(copy_id)
        if folder is not None:
            (folder / "sources.json").unlink(missing_ok=True)
            for entry in list(os.scandir(folder / "files")):
                if entry.name not in keep:
                    Path(entry.path).unlink()


def delete_copy(account_device_id: str | None, copy_id: Any, *, confirmed: bool) -> None:
    """Deletes the whole copy. Anybody but the phone it is of needs the person's yes on their own screen."""

    folder = _folder(copy_id)
    if folder is None:
        raise DeviceCopyRefused("copy_not_found")
    # MUTATION: drop this and test_a_copy_is_of_one_phone's other phone deletes it unasked.
    if not confirmed and (account_device_id is None or copy_id != _copy_id(account_device_id)):
        raise DeviceCopyRefused("needs_confirmation")
    with _copy_held(copy_id):
        # Its note first: what a stop leaves behind is no copy, and the phone's next one uses what is there.
        (folder / "copy.json").unlink(missing_ok=True)
        shutil.rmtree(folder)
