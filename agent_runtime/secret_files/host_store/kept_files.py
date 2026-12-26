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

A content no file names is deleted at once only where the person removed it here (:meth:`delete`, :meth:`removing`, a write that takes a key out).
Every other one waits: :meth:`drop_unused` writes down when it first saw it unused and deletes it at a later start of the
agent service, 30 days after that. A look that could not see everything deletes nothing.

What Hermes copied beside a key file (:meth:`copies`) goes under ``set-aside`` too: :meth:`put_copies_aside`.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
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

logger = logging.getLogger(__name__)

STORE_DIR = "secure-store"
CHECK, CHECK_VALUE = "check", b"hermes"
#: A home's key files, and the folders whose ``*.json`` are key files.
HOME_FILES = ("auth.json", ".env", ".anthropic_oauth.json", "webhook_subscriptions.json")
HOME_FOLDERS = ("mcp-tokens", "pairing", "platforms/pairing")
SHARED_FILE = "shared/nous_auth.json"
#: Copies Hermes makes in a home, each with the file it was made of (``post_update._backup_path``, ``auth._load_auth_store``);
#: a file of any other name is the person's own and stays.
HOME_COPIES = ((re.compile(r"\.env\.bak-\d{8}T\d{6}Z(\.\d+)?"), ".env"), (re.compile(r"auth\.json\.corrupt"), "auth.json"))
#: And beside a tool server's registration (``tools/mcp/auth/storage.py``).
SERVER_FOLDER, SERVER_COPY, COPY_END = "mcp-tokens", ".client.json.bak", ".bak"
#: Where the profile of a removed or half-made agent is put away, never erased (``agent_lifecycle``): ``<id>/profile``.
RETIRED = ".retired-independent-agents"
#: How long a content stays that no file names: its file may be away for a moment, or in a place not looked at.
UNUSED_FOR_S = 30 * 86400.0
_READ_MAX = 64
#: What a backup that holds such files says (:func:`holds_keys`).
KEYS_INSIDE_LINE = "This backup holds your API keys and sign-ins. Keep it where only you can open it."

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


def holds_keys(files: Iterable[tuple[Path, Path]]) -> bool:
    """Whether one of ``files`` (``(path, path in the home)``), a backup's, is a key file with something in it. A note
    that names its content in the system store holds none."""
    from hermes_cli.profiles import profile_path_is_private

    for path, rel in files:
        parts = rel.parts[2:] if len(rel.parts) >= 3 and rel.parts[0] == "profiles" else rel.parts
        if not profile_path_is_private(parts):
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            continue  # the backup names what it could not read
        ref, added = parse(path, raw)
        if not holds_nothing(path, raw if ref is None else added):
            return True
    return False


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
        self._unused = folder / "unused.json"
        self._read: dict[str, bytes] = {}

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

    def write(self, path: Path, data: bytes, *, replaced_goes: bool = False) -> str:
        path = canonical_path(path)
        replaced = self._refs_at(path) if replaced_goes else set()
        ref = self.keep_content(data)
        path.parent.mkdir(parents=True, exist_ok=True)
        _put_in_place(path, note(path, ref))
        try:
            self._remember(path, ref)
        except (HostStoreError, OSError) as exc:  # the note counts already; ``settle`` remembers it
            logger.warning("key files: %s was written and not remembered (%s)", path.name, type(exc).__name__)
        # MUTATION: leave this out and test_what_a_removal_replaces_goes_at_once reddens.
        self._let_go(replaced - {ref})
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
        present, refs = self.read(path) is not None, self._refs_at(path)
        if path.parent.is_dir() and (_bytes(path) is not None or self.known(path) is not None):
            self._remember(path, None)
        path.unlink(missing_ok=True)
        self._let_go(refs)
        return present

    def _refs_at(self, path: Path) -> set[str]:
        raw, known = _bytes(path), self.known(path)
        return {ref for ref in ((parse(path, raw)[0] if raw is not None else None), known and known.ref) if ref}

    def _let_go(self, refs: set[str]) -> None:
        """Delete what the person removed, but for what another file names. The file itself is gone already, so a look
        that fails says nothing of it: the content is then left to :meth:`drop_unused`."""
        try:
            # MUTATION: take a look that failed for an empty one and test_a_look_that_fails_deletes_nothing reddens.
            for ref in refs - self.used():
                self.contents.delete(ref)
                self._read.pop(ref, None)
        except (HostStoreError, OSError) as exc:
            logger.warning("key files: a removed content stays for now (%s)", type(exc).__name__)

    @contextlib.contextmanager
    def removing(self, folder: Path) -> Iterator[None]:
        """Around the removal of a whole profile by the person: what only its files named goes with it."""
        folder = canonical_path(folder)
        refs: set[str] = set()
        with contextlib.suppress(OSError):
            refs = self.used(folder)
        yield
        self._let_go(refs)

    def came_in(self, path: Path) -> None:
        """A program of ours put a whole plain file at *path* (a backup's): that is the newer one."""
        path = canonical_path(path)
        home, rel = self.root, path.relative_to(self.root)
        if len(rel.parts) > 2 and rel.parts[0] == "profiles":
            home = self.root.joinpath(*rel.parts[:2])
        within = path.relative_to(home)
        if within.as_posix() in HOME_FILES or rel.as_posix() == SHARED_FILE or (
                within.parent.as_posix() in HOME_FOLDERS and path.suffix == ".json"):
            if (raw := _bytes(path)) is not None and parse(path, raw)[0] is None:
                self.take_in(path, raw)

    # -- what is known of a file ------------------------------------------------------------------------------------
    @staticmethod
    def _key(path: Path) -> Optional[str]:
        folder = path.parent.stat()
        # MUTATION: use a number of 0 and test_a_disk_that_does_not_number_its_folders_is_not_taken_in reddens.
        return f"{folder.st_dev:x}-{folder.st_ino:x}/{os.path.normcase(path.name)}" if folder.st_ino else None

    def known(self, path: Path) -> Optional[Known]:
        try:
            key = self._key(path)
        except (FileNotFoundError, NotADirectoryError):
            return None
        held = None if key is None else self.known_files.read(key)
        return None if held is None else Known(held.decode() or None)

    def _remember(self, path: Path, ref: Optional[str]) -> None:
        if (key := self._key(path)) is not None:
            self.known_files.write(key, (ref or "").encode())

    def folders_told_apart(self) -> None:
        """Raises where the disk gives folders no number of their own (some network and FAT disks): what is known of one
        file would be taken for another's."""
        seen: dict[tuple[int, int], Path] = {}
        for folder in {canonical_path(path).parent for path in self.paths()}:
            try:
                found = folder.stat()
            except (FileNotFoundError, NotADirectoryError):
                continue
            if not found.st_ino or seen.setdefault((found.st_dev, found.st_ino), folder) != folder:
                raise HostStoreError("this disk does not number its folders; the files stay")

    # -- all of them ------------------------------------------------------------------------------------------------
    # Every look raises what the disk answers, but for "there is no such folder": an empty answer deletes keys.
    def homes(self) -> Iterator[Path]:
        """The root, its profiles (one still being made too), those put away, and the snapshots each of them holds."""
        profiles = self.root / "profiles"
        for home in (self.root, *_folders_of(profiles), *(kept / "profile" for kept in _folders_of(profiles / RETIRED))):
            yield home
            yield from _folders_of(home / "state-snapshots")

    def paths(self) -> Iterator[Path]:
        """Every key file there may be, there or not."""
        for home in self.homes():
            yield from (home / name for name in HOME_FILES)
            for folder in HOME_FOLDERS:
                yield from (Path(found.path) for found in _entries_of(home / folder) if found.name.lower().endswith(".json"))
        yield self.root / SHARED_FILE

    def plain(self) -> Iterator[tuple[Path, bytes]]:
        """The files that hold something and are not kept."""
        for path in map(canonical_path, self.paths()):
            if path.is_relative_to(self.root) and (raw := _bytes(path)) is not None:
                if parse(path, raw)[0] is None and not holds_nothing(path, raw):
                    yield path, raw

    def used(self, within: Optional[Path] = None) -> set[str]:
        """The ids the files name, all of them or those of one folder. Raises when one of them could not be looked at."""
        ids: set[str] = set()
        for path in map(canonical_path, self.paths()):
            if (within is None or path.is_relative_to(within)) and (raw := _bytes(path)) is not None:
                # Under a plain file it is the remembered one that counts, as :meth:`read` has it.
                ids.add(parse(path, raw)[0] or ((known := self.known(path)) and known.ref) or "")
        return ids - {""}

    def drop_unused(self, *, now: Optional[float] = None) -> int:
        """The agent service's, once at its start: write down which contents no file names, forget those named again, and
        delete the ones that were written down 30 days ago at an earlier start. Returns how many went."""
        now = time.time() if now is None else now
        blobs = {blob.name: blob for blob in self.contents.blobs()}
        unused = blobs.keys() - self._named()
        before = self._seen_unused()
        # A date in the future is a clock that was wrong: it starts anew.
        seen = {name: date if (date := before.get(name, now)) <= now else now for name in unused}
        _put_in_place(self._unused, json.dumps(seen, sort_keys=True).encode())
        due = {name for name, date in seen.items() if date <= now - UNUSED_FOR_S}
        dropped = 0
        for name in due - self._named() if due else ():  # looked at again: a file may be back
            try:
                blobs[name].unlink()
                dropped += 1
            except OSError:  # held for a moment; the next start has it
                continue
        return dropped

    def _named(self) -> set[str]:
        return {self.contents.blob_path(ref).name for ref in (*self.used(), CHECK)}

    def _seen_unused(self) -> dict[str, float]:
        """An unreadable list starts anew: each content then waits its whole time again."""
        try:
            held = json.loads(_bytes(self._unused) or b"{}")
            return {str(name): float(date) for name, date in held.items()}
        except (AttributeError, TypeError, ValueError):
            return {}

    def settle(self, aside: list[str]) -> None:
        """Put right what other programs did to the files since the last start of the agent service. *aside* gets the
        names, relative to the root, of files whose content was put aside, each as it happens."""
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
                # MUTATION: leave the copy out and test_an_old_file_never_brings_back_what_was_removed reddens.
                self._put_aside(path, raw)
                aside.append(path.relative_to(self.root).as_posix())
            if known.ref:
                self.put_note(path, known.ref)
            else:
                path.unlink(missing_ok=True)

    def copies(self) -> Iterator[tuple[Path, Path]]:
        """Every copy Hermes made of a key file, and the path of that file. A link is not one."""
        for home in self.homes():
            for found in _entries_of(home):
                source = next((name for shape, name in HOME_COPIES if shape.fullmatch(found.name)), None)
                if source and found.is_file(follow_symlinks=False):
                    yield Path(found.path), home / source
            for found in _entries_of(home / SERVER_FOLDER):
                if found.name.endswith(SERVER_COPY) and found.is_file(follow_symlinks=False):
                    yield Path(found.path), Path(found.path.removesuffix(COPY_END))

    def put_copies_aside(self) -> list[str]:
        """The agent service's, once at its start. Returns the names, relative to the root, of the copies that stay
        because they could not be read, were not given back by the store, or could not be removed; the next start tries again."""
        stay: list[str] = []
        for path, source in self.copies():
            path = canonical_path(path)
            if not path.is_relative_to(self.root):
                continue
            try:
                if (raw := _bytes(path)) is None:
                    continue
                ref, added = parse(source, raw)
                if holds_nothing(source, raw if ref is None else added):
                    continue  # a copied note
                # By its content, so that a copy that cannot be removed is held once, not once a start.
                self._put_aside(path, raw, f"copies/{hashlib.sha256(raw).hexdigest()}")
                if _bytes(path) != raw:
                    raise HostStoreError("written since it was read")
                path.unlink()
            except (HostStoreError, OSError):
                stay.append(path.relative_to(self.root).as_posix())
        return stay

    def take_in(self, path: Path, raw: bytes) -> None:
        """Copy, read the copy back, and only then replace the file."""
        ref = self.keep_content(raw)
        if self.contents.read(ref) != raw:
            raise HostStoreError(f"the system store did not give back what was kept for {path.name}; the file stays")
        self.put_note(path, ref)

    def _put_aside(self, path: Path, raw: bytes, under: Optional[str] = None) -> None:
        under = under or f"{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}/{uuid.uuid4().hex[:8]}"
        name = f"{under}/{path.relative_to(self.root).as_posix()}"
        self.set_aside.write(name, raw)
        if self.set_aside.read(name) != raw:
            raise HostStoreError(f"the system store did not give back what was put aside for {path.name}; the file stays")


def _bytes(path: Path) -> Optional[bytes]:
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (IsADirectoryError, PermissionError):  # Windows refuses to open a folder with the second
        if path.is_dir():
            return None
        raise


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


def _entries_of(folder: Path) -> list[os.DirEntry[str]]:
    try:
        with os.scandir(folder) as found:
            return sorted(found, key=lambda entry: entry.name)
    # MUTATION: catch OSError and test_a_look_that_fails_deletes_nothing reddens.
    except (FileNotFoundError, NotADirectoryError):
        return []


def _folders_of(folder: Path) -> list[Path]:
    return [Path(found.path) for found in _entries_of(folder) if found.is_dir()]
