"""The desktop's kept files: a key file stays at its path as a note, its content lies in the system store.

``KeptFiles`` answers the reads, writes and deletes of :mod:`.secret_files` where the binding carries one (Windows'
bundled desktop). Each write stores the content under a fresh random id and then replaces the file, in one step, by a
note naming that id. So what upstream does with the FILE goes on working with no seam: it exists, its time and bytes
change with every write (caches keyed by them), a copied, renamed or restored file is the same content, a removed one is
gone. A copy is never an alias: a write to either gives that one an id of its own.

Beside the contents, ``known`` remembers for each file (by its folder's identity on the disk, so a renamed profile keeps
it and a new profile of an old name does not) the id last written, or that it was removed. A whole plain file that turns
up where one is known tells no time of its own, so the store's value stays the answer (:meth:`read`) and
:meth:`settle` puts the file's content under ``set-aside``. One that is not known was never kept: it counts until the
agent service takes it in. Lines added below the note of an ``.env`` are newer than the note by their place, and count.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, NamedTuple, Optional

from agent_runtime.secret_files.host_store.binding import HostStoreError, canonical_path
from agent_runtime.secret_files.host_store.desktop import SecretUnreadable
from agent_runtime.vocabulary import register_process_state
from utils import atomic_replace

__layer__ = "stores"

STORE_DIR = "secure-store"
CHECK, CHECK_VALUE = "check", b"hermes"
#: A home's key files, and the folders whose ``*.json`` are key files.
HOME_FILES = ("auth.json", ".env", ".anthropic_oauth.json", "webhook_subscriptions.json")
HOME_FOLDERS = ("mcp-tokens", "pairing", "platforms/pairing")
SHARED_FILE = "shared/nous_auth.json"
#: An unreferenced content younger than this may belong to a write or a copy under way in another process.
UNUSED_AFTER_S = 3600.0
_LOOK_EVERY_S = 600.0
_READ_MAX = 64

_REF = rb"([0-9a-f]{32})"
_JSON_NOTE = re.compile(rb'\{"kept_in_the_system_store": "' + _REF + rb'"\}\n?')
_LINE_NOTE = re.compile(rb"# Kept in this computer's system store: " + _REF + rb"\r?\n?")


def note(path: Path, ref: str) -> bytes:
    if path.suffix == ".json":
        return b'{"kept_in_the_system_store": "' + ref.encode() + b'"}\n'
    return b"# Kept in this computer's system store: " + ref.encode() + b"\n"


def parse(path: Path, raw: bytes) -> tuple[Optional[str], bytes]:
    """``(id, lines added below the note)``; ``(None, raw)`` for a plain file."""
    if path.suffix == ".json":
        found = _JSON_NOTE.fullmatch(raw)
        return (found[1].decode(), b"") if found else (None, raw)
    found = _LINE_NOTE.match(raw)
    return (found[1].decode(), raw[found.end():]) if found else (None, raw)


def holds_nothing(path: Path, raw: bytes) -> bool:
    """A seeded, comment-only ``.env`` or an empty object: nothing to keep."""
    if path.suffix == ".json":
        try:
            return not raw.strip() or json.loads(raw) in ({}, [], None)
        except ValueError:
            return False
    return all(not line.strip() or line.lstrip().startswith(b"#") for line in raw.splitlines())


_told: dict[str, Any] = {}


def tell(place: str, reason: Optional[str] = None, set_aside: Iterable[str] = ()) -> None:
    _told.update(place=place, reason=reason, set_aside=list(set_aside))


def told() -> dict[str, Any]:
    """Where this agent service's key files are: ``place`` (``system_store`` | ``file``); ``reason`` when they are plain
    files though this computer has a store (``no_store``, ``in_use``, ``failed``); the names put aside at this start."""
    return {"place": "file", "reason": None, "set_aside": [], **_told}


register_process_state(__name__, _told.clear, holds=("_told",))


class Known(NamedTuple):
    ref: Optional[str]  # None: it was removed here


class KeptFiles:
    """The kept files under *root*. *open_store* gives the system store over a folder; every method may raise its errors."""

    def __init__(self, root: Path, open_store: Callable[[Path], Any]) -> None:
        self.root = canonical_path(root)
        folder = self.root / STORE_DIR
        self.contents = open_store(folder / "contents")
        self.known_files, self.set_aside = open_store(folder / "known"), open_store(folder / "set-aside")
        self._read: dict[str, bytes] = {}
        self._looked = time.monotonic()

    # -- the one test entry -----------------------------------------------------------------------------------------
    def write_check(self) -> None:
        self.contents.write(CHECK, CHECK_VALUE)

    def check(self) -> None:
        """Raises :class:`SecretUnreadable` when what this store kept is not to be opened, or is not there any more."""
        if self.contents.read(CHECK) != CHECK_VALUE:
            raise SecretUnreadable("the system store's own test entry is missing")

    # -- one file ---------------------------------------------------------------------------------------------------
    def read(self, path: Path) -> Optional[bytes]:
        path = canonical_path(path)
        raw = _bytes(path)
        if raw is None:
            return None
        ref, added = parse(path, raw)
        if ref is not None:
            held = self._content(ref)
            if not added.strip():
                return held
            return (held or b"").rstrip(b"\r\n") + (b"\n" if held else b"") + added
        known = self.known(path)
        # MUTATION: answer ``raw`` and test_an_old_file_never_brings_back_what_was_removed reddens.
        return raw if known is None else None if known.ref is None else self._content(known.ref)

    def _content(self, ref: str) -> Optional[bytes]:
        """An id's content never changes, so one look is enough while the process has it in use."""
        held = self._read.get(ref)
        if held is None and (held := self.contents.read(ref)) is not None:
            if len(self._read) >= _READ_MAX:
                self._read.clear()
            self._read[ref] = held
        return held

    def write(self, path: Path, data: bytes) -> str:
        path = canonical_path(path)
        ref = self.keep_content(data)
        self.put_note(path, ref)
        if time.monotonic() - self._looked > _LOOK_EVERY_S:
            self.drop_unused()
        return ref

    def keep_content(self, data: bytes) -> str:
        ref = uuid.uuid4().hex
        self.contents.write(ref, bytes(data))
        return ref

    def put_note(self, path: Path, ref: str) -> None:
        """From this step on *path* is kept. The content must lie in the store already."""
        path.parent.mkdir(parents=True, exist_ok=True)
        _put_in_place(path, note(path, ref))
        self._remember(path, ref)

    def delete(self, path: Path) -> bool:
        path = canonical_path(path)
        raw, present = _bytes(path), self.read(path) is not None
        known = self.known(path)
        if path.parent.is_dir() and (raw is not None or known is not None):
            self._remember(path, None)
        path.unlink(missing_ok=True)
        refs = {ref for ref in ((parse(path, raw)[0] if raw is not None else None), known and known.ref) if ref}
        for ref in refs - self.used():
            self.contents.delete(ref)
            self._read.pop(ref, None)
        return present

    # -- what is known of a file ------------------------------------------------------------------------------------
    @staticmethod
    def _key(path: Path) -> str:
        return f"{path.parent.stat().st_ino}/{os.path.normcase(path.name)}"

    def known(self, path: Path) -> Optional[Known]:
        try:
            held = self.known_files.read(self._key(path))
        except FileNotFoundError:
            return None
        return None if held is None else Known(held.decode() or None)

    def _remember(self, path: Path, ref: Optional[str]) -> None:
        self.known_files.write(self._key(path), (ref or "").encode())

    # -- all of them ------------------------------------------------------------------------------------------------
    def homes(self) -> Iterator[Path]:
        """The root, its profiles (one still being made too) and the snapshots each of them holds."""
        for home in (self.root, *_folders_of(self.root / "profiles")):
            yield home
            yield from _folders_of(home / "state-snapshots")

    def paths(self) -> Iterator[Path]:
        """Every key file there may be, there or not."""
        for home in self.homes():
            yield from (home / name for name in HOME_FILES)
            for folder in HOME_FOLDERS:
                yield from sorted((home / folder).glob("*.json"))
        yield self.root / SHARED_FILE

    def plain(self) -> Iterator[tuple[Path, bytes]]:
        """The files that hold something and are not kept."""
        for path in map(canonical_path, self.paths()):
            if path.is_relative_to(self.root) and (raw := _bytes(path)) is not None:
                if parse(path, raw)[0] is None and not holds_nothing(path, raw):
                    yield path, raw

    def used(self) -> set[str]:
        raws = ((path, _bytes(path)) for path in map(canonical_path, self.paths()))
        return {ref for path, raw in raws if raw is not None and (ref := parse(path, raw)[0])}

    def drop_unused(self, *, now: Optional[float] = None) -> int:
        """Delete the contents no file names any more. Returns how many."""
        self._looked = time.monotonic()
        keep = {self.contents.blob_path(ref).name for ref in (*self.used(), CHECK)}
        before, dropped = (now or time.time()) - UNUSED_AFTER_S, 0
        for blob in self.contents.blobs():
            try:
                if blob.name not in keep and blob.stat().st_mtime < before:
                    blob.unlink()
                    dropped += 1
            except OSError:  # taken by another process's look, or held for a moment
                continue
        return dropped

    def settle(self) -> list[str]:
        """Put right what other programs did to the files since the last start of the agent service. Returns the names,
        relative to the root, of files whose content was put aside."""
        aside: list[str] = []
        for path in map(canonical_path, self.paths()):
            if not path.is_relative_to(self.root) or not path.parent.is_dir():
                continue
            raw, known = _bytes(path), self.known(path)
            if raw is None:
                if known is not None and known.ref is not None:
                    self._remember(path, None)  # removed by a program that knows only the file
                continue
            ref, added = parse(path, raw)
            if ref is not None:
                if added.strip():
                    self.write(path, self.read(path) or b"")
                elif known is None or known.ref != ref:
                    self._remember(path, ref)
                continue
            held = self.contents.read(known.ref) if known is not None and known.ref else None
            if known is None or (known.ref and held is None):
                if not holds_nothing(path, raw):
                    self.take_in(path, raw)
                continue
            if raw != held and not holds_nothing(path, raw):
                # MUTATION: leave the copy out and test_a_file_that_differs_is_put_aside_once reddens.
                self._put_aside(path, raw)
                aside.append(path.relative_to(self.root).as_posix())
            if known.ref:
                self.put_note(path, known.ref)
            else:
                path.unlink(missing_ok=True)
        self.drop_unused()
        return aside

    def take_in(self, path: Path, raw: bytes) -> None:
        """Copy, read the copy back, and only then replace the file."""
        ref = self.keep_content(raw)
        if self.contents.read(ref) != raw:
            raise HostStoreError(f"the system store did not give back what was kept for {path.name}; the file stays")
        self.put_note(path, ref)

    def _put_aside(self, path: Path, raw: bytes) -> None:
        name = f"{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}/{uuid.uuid4().hex[:8]}/{path.relative_to(self.root).as_posix()}"
        self.set_aside.write(name, raw)
        if self.set_aside.read(name) != raw:
            raise HostStoreError(f"the system store did not give back what was put aside for {path.name}; the file stays")


def _bytes(path: Path) -> Optional[bytes]:
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None


def _put_in_place(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".note-tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        atomic_replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def look(root: Path, open_store: Callable[[Path], Any]) -> None:
    """Whether the store opens what it keeps under *root*, writing nothing. Raises as :meth:`KeptFiles.check` does."""
    if not (canonical_path(root) / STORE_DIR / "contents").is_dir():
        raise SecretUnreadable("the system store's folder is missing")
    KeptFiles(root, open_store).check()


def _folders_of(folder: Path) -> list[Path]:
    try:
        return [home for home in sorted(folder.iterdir()) if home.is_dir()]
    except OSError:
        return []
