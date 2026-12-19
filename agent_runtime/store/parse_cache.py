"""Process-wide, mtime-keyed parse cache for hot, idempotent file loads.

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

**The disk tier (D1.05 CF-2).** The memo is per process, so every new process
(a serve boot, each CLI child) paid every parse again: ~2,000 SKILL.md
frontmatter parses, ~4.8 s, on the operator's store. A :class:`DiskTier` under
the memo, for ONE loader family at a time, persists ``{path: [stamp, value]}``
to ``<store_root>/derived_cache/<file>``: loaded once per process on the first
memo miss, validated per entry by the SAME stamp the memo keys on (a stale
entry misses and re-parses), written back only by :meth:`DiskTier.flush`, which
the serve's idle keeper runs on its tick (:func:`on_disk_tier_dirty`) -- never the turn thread -- and
which this module also runs once at interpreter exit for every tier with
unflushed loads (:func:`flush_disk_tiers`), so a process that never idles (a
CLI child, a serve that exits before its first tick) still leaves its parses
for the next one. A value
that does not survive a JSON round trip unchanged (a YAML date, an int key) is
served from memory and never persisted, so a disk hit is always the value a
fresh parse would return.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from agent_runtime.vocabulary import register_process_state

__layer__ = "models"

_MISSING = object()
_MAX_ENTRIES = 4096

_value_cache: dict[tuple, Any] = {}
_sha_cache: dict[tuple, str] = {}

#: The racy-stamp window (RT-PARSE-CACHE-SAME-TICK-REWRITE), as git's racy-index rule: a stamp this
#: young may still be shared by a same-size rewrite inside one filesystem clock tick (~15.6 ms on
#: Windows, where ctime is creation time; Linux's coarse ctime clock ticks in ms), so a parse of it is
#: served but never memoized. A memoized stamp is therefore older than the window, and any later
#: rewrite lands a newer one. Several Windows ticks wide; a file this fresh is re-parsed, not wrong.
RACY_STAMP_NS = 100_000_000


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
    path: Path, loader: Callable[[Path], Any], *, default: Any = None, disk: DiskTier | None = None,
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
    cached = _value_cache.get(key, _MISSING)
    if cached is not _MISSING:
        return cached
    if disk is not None:
        stored = disk.get(key)
        if stored is not _MISSING:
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


#: Bump when the on-disk shape changes; a file with another version is ignored.
DISK_TIER_VERSION = 1

#: Past this many entries a flush drops the ones whose file is gone.
_DISK_TIER_PRUNE_AT = 16384

_DISK_TIERS: list[DiskTier] = []
_EXIT_FLUSH = {"armed": False}
#: What a tier calls after it records a fresh load: the serve's idle keeper sets it (chat-turn arms its
#: thread, whose tick runs :func:`flush_disk_tiers`), so a tier never names who writes it back. None
#: outside a serve: the exit flush alone writes.
_DIRTY_HOOK: dict[str, Callable[[], Any] | None] = {"hook": None}


def on_disk_tier_dirty(hook: Callable[[], Any] | None) -> None:
    """Call ``hook`` after any tier records a fresh load (None: stop). Never raises into the load."""

    _DIRTY_HOOK["hook"] = hook


def flush_disk_tiers() -> list[str]:
    """Flush every tier's unflushed loads; the filenames that wrote. Never raises."""

    wrote = []
    for tier in list(_DISK_TIERS):  # noqa: PERF101 — snapshot: the idle flusher runs off-thread while a tier may register
        try:
            if tier.flush():
                wrote.append(tier.filename)
        except Exception:
            continue
    return wrote


def _arm_exit_flush() -> None:
    """The first fresh load of a process registers the one exit-time flush."""

    if not _EXIT_FLUSH["armed"]:
        _EXIT_FLUSH["armed"] = True
        atexit.register(flush_disk_tiers)


def _disarm_exit_flush() -> None:
    atexit.unregister(flush_disk_tiers)
    _EXIT_FLUSH["armed"] = False


def _derived_cache_target(filename: str) -> Path | None:
    try:
        # Imported here: the install root's resolution reads this module's cache, so a top-level import of the
        # locations (which read the install root) would close a cycle.
        from agent_runtime.store.locations import derived_cache_dir

        return derived_cache_dir() / filename
    except Exception:  # an unresolvable / probe-fenced store root: no disk tier
        return None


def _read_disk_entries(target: Path) -> dict[str, Any]:
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict) or raw.get("version") != DISK_TIER_VERSION:
        return {}
    entries = raw.get("entries")
    return entries if isinstance(entries, dict) else {}


class _RootFile:
    """One store root's file for a tier: what it held when first read, plus this process's loads."""

    __slots__ = ("entries", "delta")

    def __init__(self, entries: dict[str, Any]):
        self.entries = entries
        self.delta: dict[str, Any] = {}


class DiskTier:
    """A cross-process tier under :func:`cached_by_mtime` for ONE loader family.

    ``filename`` names the family's file under ``derived_cache_dir()``,
    resolved on every memo miss. Each store root's file is its own
    :class:`_RootFile`, keyed by its path, so a process serving two store roots
    reads and writes each root's file and one root's unflushed loads never give
    way to another's. A fresh load calls the process's dirty hook
    (:func:`on_disk_tier_dirty`), which schedules :func:`flush_disk_tiers` on the
    idle path. Never raises.
    """

    def __init__(self, filename: str):
        self.filename = filename
        self._lock = threading.Lock()
        self._roots: dict[Path, _RootFile] = {}
        _DISK_TIERS.append(self)

    def _bind(self) -> _RootFile | None:
        """The current store root's file, read on its first use in this process (lock held)."""

        target = _derived_cache_target(self.filename)
        if target is None:
            return None
        # MUTATION: keep one slot (drop every other root's file here) and
        # test_parse_cache's two-store-roots row reddens: the first root's loads never reach its file.
        root_file = self._roots.get(target)
        if root_file is None:
            root_file = self._roots[target] = _RootFile(_read_disk_entries(target))
        return root_file

    def get(self, key: tuple) -> Any:
        """The stored value for this exact stamp, else the module's miss sentinel."""

        try:
            with self._lock:
                root_file = self._bind()
                if root_file is None:
                    return _MISSING
                row = root_file.entries.get(key[0])
        except Exception:
            return _MISSING
        if isinstance(row, list) and len(row) == 2 and row[0] == list(key[1:]):
            return row[1]
        return _MISSING

    def put(self, key: tuple, value: Any) -> None:
        try:
            if json.loads(json.dumps(value)) != value:
                return  # would come back different from a fresh parse: memory only
        except (TypeError, ValueError):
            return
        try:
            with self._lock:
                root_file = self._bind()
                if root_file is None:
                    return
                row = [list(key[1:]), value]
                root_file.entries[key[0]] = row
                root_file.delta[key[0]] = row
            _arm_exit_flush()
            hook = _DIRTY_HOOK["hook"]
            if hook is not None:
                hook()
        except Exception:
            return

    def flush(self) -> bool:
        """Merge this process's fresh loads into each store root's file; True when one wrote.

        Re-reads each file first, so a second process's flush is merged, not
        overwritten. A failed write keeps that root's delta for the next flush.
        """

        with self._lock:
            pending = [(target, root_file, dict(root_file.delta))
                       for target, root_file in self._roots.items() if root_file.delta]
        wrote = False
        for target, root_file, delta in pending:
            wrote = self._flush_root(target, root_file, delta) or wrote
        return wrote

    def _flush_root(self, target: Path, root_file: _RootFile, delta: dict[str, Any]) -> bool:
        if not target.parent.parent.is_dir():  # never create a store root out of nothing
            return False
        merged = _read_disk_entries(target)
        merged.update(delta)
        if len(merged) > _DISK_TIER_PRUNE_AT:
            merged = {path: row for path, row in merged.items() if os.path.exists(path)}
        try:
            from .json_document import write_side_file  # a derived cache: no store event, by rule

            target.parent.mkdir(parents=True, exist_ok=True)
            write_side_file(target, {"version": DISK_TIER_VERSION, "entries": merged},
                              indent=None, separators=(",", ":"))
        except Exception:
            return False
        with self._lock:
            if self._roots.get(target) is root_file:
                root_file.entries.update(merged)
                for path, row in delta.items():
                    if root_file.delta.get(path) is row:
                        del root_file.delta[path]
        return True

    def reset(self) -> None:
        """Forget every loaded file and any unflushed loads (tests / explicit invalidation)."""

        with self._lock:
            self._roots = {}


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


def clear_parse_cache() -> None:
    """Drop all cached entries (tests / explicit invalidation).

    Disk tiers forget their loaded file and unflushed loads; the files on disk
    stay (each entry is validated by its stamp, so a kept file is never wrong).
    """

    _value_cache.clear()
    _sha_cache.clear()
    for tier in _DISK_TIERS:
        tier.reset()


def _reset_process_state() -> None:
    clear_parse_cache()
    _disarm_exit_flush()
    _DIRTY_HOOK["hook"] = None


#: Process-wide, no profile shares an entry: the two memos are keyed by the file's own identity
#: (path, device, inode, ctime, mtime, size) and hold a pure parse of its bytes, so two profiles
#: reading one file get the one parse a fresh read would give; ``_DISK_TIERS`` is the registry of
#: loader-family tiers, each keeping every store root's file apart (:class:`DiskTier`); and
#: ``_EXIT_FLUSH`` arms the process's one exit-time flush, which flushes every root; ``_DIRTY_HOOK``
#: is the idle keeper's arm, set when a serve binds its registry.
register_process_state(
    __name__, _reset_process_state,
    holds=("_value_cache", "_sha_cache", "_DISK_TIERS", "_EXIT_FLUSH", "_DIRTY_HOOK"))
