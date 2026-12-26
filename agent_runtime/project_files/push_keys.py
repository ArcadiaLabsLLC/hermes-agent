"""Which files of a folder hold a password or a key, asked before its first or next push sends them (``runtime.files.keys``).

A push sends commits, so it is the files of every commit that no remote has that are read, not those of the folder: a
key that was taken out of a file again still goes out with the commit that held it. A folder with no git yet has only its
files, those its first commit would take (``.env*`` and what ``.gitignore`` names never go). Each file is asked with the
one check of what leaves this computer (``realm_kit.key_line_of``). The answer names files and lines, never a value.
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from agent_runtime.project_files.reader import _canonical_root
from agent_runtime.project_files.rules import ProjectFileRefusal
from agent_runtime.vocabulary import run_git

__layer__ = "stores"
__all__ = ["keys_in_push"]

#: What one answer reads at most; past it ``complete`` is False and the person is told that not everything was read.
MAX_SECONDS = 60.0
MAX_BYTES = 1 << 29
#: A bigger file is not read: it is a film or a disk image, and git hosts refuse it at 100 MB.
MAX_FILE_BYTES = 1 << 26
_BATCH_BYTES = 1 << 25
MAX_FOUND = 200


def keys_in_push(root: str) -> dict[str, Any]:
    """``{files: [{path, line, now}], complete}``: ``now`` is False for a file that holds the key only in an older
    commit, so changing the file does not help. The newest place of each path is told."""

    folder = Path(_canonical_root(root))
    found: dict[str, dict[str, Any]] = {}
    contents = _committed(folder) if (folder / ".git").exists() else _to_be_committed(folder)
    try:
        complete = _read_all(contents, found)
    except subprocess.TimeoutExpired:
        complete = False
    return {"files": sorted(found.values(), key=lambda row: row["path"]), "complete": complete}


def _read_all(contents: Iterable[tuple[str, bool, bytes | None]], found: dict[str, dict[str, Any]]) -> bool:
    from agent_runtime.realm_kit import key_line_of

    until, left, complete = time.monotonic() + MAX_SECONDS, MAX_BYTES, True
    for path, now, data in contents:
        if data is None:
            complete = False
            continue
        left -= len(data)
        # MUTATION: never stop here and test_a_push_too_big_to_read_whole_says_so answers complete.
        if left < 0 or time.monotonic() > until or len(found) >= MAX_FOUND:
            return False
        line = None if path in found else key_line_of([data])
        if line is not None:
            found[path] = {"path": path, "line": line, "now": now}
    return complete


def _git_bytes(folder: Path, *args: str, data: bytes | None = None, config: tuple[str, ...] = ()) -> bytes:
    done = run_git(list(args), repo=folder, text=False, input=data, timeout=MAX_SECONDS, config=config)
    if done.returncode != 0:
        raise ProjectFileRefusal("not_a_git_root", f"git could not read {folder.name}")
    return done.stdout


def _to_be_committed(folder: Path) -> Iterator[tuple[str, bool, bytes | None]]:
    """The files the first commit would take, asked of git with an empty repository beside the folder."""

    with tempfile.TemporaryDirectory(prefix="hermes-push-keys-") as tmp:
        _git_bytes(Path(tmp), "init", "-q")
        listed = _git_bytes(Path(tmp), "--work-tree", str(folder), "ls-files", "--others", "--exclude-standard", "-z")
    for name in listed.decode("utf-8", "surrogateescape").split("\0"):
        file = folder / name
        if not name or file.name.startswith(".env") or file.is_symlink() or not file.is_file():
            continue
        yield name, True, file.read_bytes() if file.stat().st_size <= MAX_FILE_BYTES else None


def _committed(folder: Path) -> Iterator[tuple[str, bool, bytes | None]]:
    """Each file of each commit no remote has, the newest first."""

    if run_git(["rev-parse", "-q", "--verify", "HEAD"], repo=folder).returncode != 0:
        return
    names: dict[bytes, list[str]] = {}
    # MUTATION: list ``HEAD^{tree}`` instead and test_a_key_taken_out_again_is_still_in_the_push reddens.
    for line in _git_bytes(folder, "rev-list", "--objects", "HEAD", "--not", "--remotes").splitlines():
        sha, _, path = line.partition(b" ")
        if path:
            names.setdefault(sha, []).append(path.decode("utf-8", "surrogateescape"))
    tip = set()
    for row in _git_bytes(folder, "ls-tree", "-r", "-z", "HEAD").split(b"\0"):
        about, _, path = row.partition(b"\t")
        if path:
            tip.add((path.decode("utf-8", "surrogateescape"), about.split()[2]))
    for sha, data in _blobs(folder, names):
        for path in names[sha]:
            yield path, (path, sha) in tip, data


def _blobs(folder: Path, shas: Iterable[bytes]) -> Iterator[tuple[bytes, bytes | None]]:
    asked = b"".join(sha + b"\n" for sha in shas)
    batch, size = [], 0
    for row in _git_bytes(folder, "cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)", data=asked).splitlines():
        sha, kind, length = row.split()
        if kind != b"blob":
            continue
        if int(length) > MAX_FILE_BYTES:
            yield sha, None
            continue
        if batch and size + int(length) > _BATCH_BYTES:
            yield from _read_blobs(folder, batch)
            batch, size = [], 0
        batch.append(sha)
        size += int(length)
    if batch:
        yield from _read_blobs(folder, batch)


def _read_blobs(folder: Path, shas: list[bytes]) -> Iterator[tuple[bytes, bytes]]:
    out, at = _git_bytes(folder, "cat-file", "--batch", data=b"\n".join(shas) + b"\n"), 0
    for sha in shas:
        head = out.index(b"\n", at)
        length = int(out[at:head].split()[2])
        yield sha, out[head + 1:head + 1 + length]
        at = head + 1 + length + 1
