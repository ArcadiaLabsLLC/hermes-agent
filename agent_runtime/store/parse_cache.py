"""The cross-process disk tier under the file memo, for hot file loads.

The memo itself (``agent_runtime.vocabulary.file_memo``: ``cached_by_mtime``, ``cached_yaml_file``,
``cached_file_sha256``) is per process and lives in vocabulary, below every feature. It is keyed by
``(path, device, inode, ctime_ns, mtime_ns, size)``, and a stamp younger than its ``RACY_STAMP_NS`` is never
memoized.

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
import json
import os
import threading
from pathlib import Path
from typing import Any, Callable

from agent_runtime.store.locations import derived_cache_dir
from agent_runtime.vocabulary import MEMO_MISS, clear_file_memo, register_process_state

__layer__ = "models"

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
    """A cross-process tier under the file memo's ``cached_by_mtime`` for ONE loader family.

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
                    return MEMO_MISS
                row = root_file.entries.get(key[0])
        except Exception:
            return MEMO_MISS
        if isinstance(row, list) and len(row) == 2 and row[0] == list(key[1:]):
            return row[1]
        return MEMO_MISS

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


def clear_parse_cache() -> None:
    """Drop all cached entries (tests / explicit invalidation).

    Disk tiers forget their loaded file and unflushed loads; the files on disk
    stay (each entry is validated by its stamp, so a kept file is never wrong).
    """

    clear_file_memo()
    for tier in _DISK_TIERS:
        tier.reset()


def _reset_process_state() -> None:
    clear_parse_cache()
    _disarm_exit_flush()
    _DIRTY_HOOK["hook"] = None


#: Process-wide, no profile shares an entry: ``_DISK_TIERS`` is the registry of
#: loader-family tiers, each keeping every store root's file apart (:class:`DiskTier`); and
#: ``_EXIT_FLUSH`` arms the process's one exit-time flush, which flushes every root; ``_DIRTY_HOOK``
#: is the idle keeper's arm, set when a serve binds its registry.
register_process_state(
    __name__, _reset_process_state,
    holds=("_DISK_TIERS", "_EXIT_FLUSH", "_DIRTY_HOOK"))
