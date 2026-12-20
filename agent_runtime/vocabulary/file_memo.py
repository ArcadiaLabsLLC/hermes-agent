"""Process-wide, stamp-keyed memo for hot, idempotent file loads.

Snapshot builds resolve every persona's profile/skill/config state, and each
persona summary re-resolves the same profile + skill tree several times (readiness
+ four tool-visibility passes). Those leaf loads — YAML config/meta files, skill
frontmatter, file hashes — are pure functions of file content, so re-parsing them
dozens of times per build is wasted work (profiled as the dominant snapshot cost:
YAML scanning ≫ everything else).

This caches by ``(path, device, inode, ctime_ns, mtime_ns, size)`` so a file edit invalidates the entry
(safe in a long-lived daemon) while repeats within a build are free. A stamp younger than
:data:`RACY_STAMP_NS` is never memoized (a same-tick rewrite could share it). Caches are
bounded and self-clearing.

A loader family may put a cross-process tier under the memo (``disk``: any object with ``get(stamp)``, answering
:data:`MEMO_MISS` on a miss, and ``put(stamp, value)``); the store's ``parse_cache.DiskTier`` is the one there is. The
memo lives here, below every feature, so the install root's resolution can read its config through it without
reaching into the store (row ``RT-PKG-THE-INSTALL-ROOT-RESOLUTION-NO-LONGER-REACHES-INTO-THE-STORE``).
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any, Callable, Protocol

from agent_runtime.vocabulary.process_state import register_process_state

__layer__ = "models"

#: What a tier's ``get`` answers for a stamp it does not hold.
MEMO_MISS = object()
_MAX_ENTRIES = 4096

_value_cache: dict[tuple, Any] = {}
_sha_cache: dict[tuple, str] = {}

#: The racy-stamp window (RT-PARSE-CACHE-SAME-TICK-REWRITE), as git's racy-index rule: a stamp this
#: young may still be shared by a same-size rewrite inside one filesystem clock tick (~15.6 ms on
#: Windows, where ctime is creation time; Linux's coarse ctime clock ticks in ms), so a parse of it is
#: served but never memoized. A memoized stamp is therefore older than the window, and any later
#: rewrite lands a newer one. Several Windows ticks wide; a file this fresh is re-parsed, not wrong.
RACY_STAMP_NS = 100_000_000


class MemoTier(Protocol):
    """A cross-process tier under :func:`cached_by_mtime`: keyed by the same stamp the memo keys on."""

    def get(self, key: tuple) -> Any: ...

    def put(self, key: tuple, value: Any) -> None: ...


def _now_ns() -> int:
    return time.time_ns()


def _stamp(path: Path) -> tuple | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (str(path), st.st_dev, st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size)


def _racy(key: tuple) -> bool:
    """True while *key*'s newest time is inside :data:`RACY_STAMP_NS` of now (do not memoize it)."""

    # MUTATION: answer False and test_parse_cache's same-tick rewrite row reddens.
    return _now_ns() - max(key[3], key[4]) < RACY_STAMP_NS


def _bounded_set(cache: dict, key: tuple, value: Any) -> None:
    if len(cache) >= _MAX_ENTRIES:
        cache.clear()
    cache[key] = value


def cached_by_mtime(
    path: Path, loader: Callable[[Path], Any], *, default: Any = None, disk: MemoTier | None = None,
) -> Any:
    """Return ``loader(path)``, memoized by the file's identity+mtime.

    On a missing file or loader error, returns ``default`` (and does not cache,
    so a transient error self-heals on the next call). With ``disk``, a memo
    miss asks that cross-process tier before calling ``loader``, and a fresh
    load is offered back to it.
    """

    key = _stamp(path)
    if key is None:
        return default
    cached = _value_cache.get(key, MEMO_MISS)
    if cached is not MEMO_MISS:
        return cached
    if disk is not None:
        stored = disk.get(key)
        if stored is not MEMO_MISS:
            _bounded_set(_value_cache, key, stored)
            return stored
    try:
        value = loader(path)
    except Exception:
        return default
    if _racy(key):
        return value
    _bounded_set(_value_cache, key, value)
    if disk is not None:
        disk.put(key, value)
    return value


def cached_yaml_file(path: Path, *, default: Any = None) -> Any:
    """mtime-cached ``yaml_io.load`` of a file. Returns ``default`` if absent/bad."""

    def _load(p: Path) -> Any:
        from agent_runtime.vocabulary import yaml_io

        return yaml_io.load(p.read_text(encoding="utf-8"))

    return cached_by_mtime(path, _load, default=default)


def cached_file_sha256(path: Path) -> str:
    """mtime-cached SHA-256 of a file (same ``sha256:<hex>`` shape as the original).

    Falls back to a direct (uncached) hash when the file cannot be stat'd, so the
    original FileNotFoundError semantics are preserved for callers that don't
    guard existence.
    """

    key = _stamp(path)
    if key is not None:
        hit = _sha_cache.get(key)
        if hit is not None:
            return hit
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    value = "sha256:" + digest.hexdigest()
    if key is not None and not _racy(key):
        _bounded_set(_sha_cache, key, value)
    return value


def clear_file_memo() -> None:
    """Drop every memoized parse and hash (tests / explicit invalidation)."""

    _value_cache.clear()
    _sha_cache.clear()


#: Process-wide, no profile shares an entry: the two memos are keyed by the file's own identity
#: (path, device, inode, ctime, mtime, size) and hold a pure parse of its bytes, so two profiles
#: reading one file get the one parse a fresh read would give.
register_process_state(__name__, clear_file_memo, holds=("_value_cache", "_sha_cache"))
