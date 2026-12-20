"""A ``mode=ro`` open of a WAL store in a directory this process cannot write.

Fork-owned (RT-SESSIONS-EXPORT-HOME-WRITES). SQLite opens a WAL-mode database
read-only only when its ``-shm`` and ``-wal`` files exist or can be created
(https://www.sqlite.org/wal.html#readonly). In a home whose directory is not
writable — the owner-chat import reads the owner's store from another account —
neither can be created, and the first SELECT fails with "attempt to write a
readonly database".

When the directory is not writable AND no ``-wal`` file exists, the store is
fully checkpointed and no WAL writer is attached (a WAL writer keeps its
``-wal`` while connected), so ``immutable=1`` reads the file as it stands
without asking SQLite for the shared-memory index. Any other case keeps the
plain ``mode=ro`` URI, so a writable home is byte-identical to upstream.

The seam: :func:`install` rebinds ``read_only_db_uri`` through
:func:`snapshot_when_unwritable` where upstream's store reader binds it — the
name ``persistence.sqlite._holder`` imported from ``persistence.sqlite._state.holders``
(``StoreHolder._connect_read_only``, the open of every ``open_persistence_reader``
handle). No upstream file changes: the entry points' process-start call
(``hermes_cli.fork_install.desktop_secure_store.bind_desktop_host_store_or_exit``, ``hermes_cli.main``'s fork seam)
installs it, and a reader module not loaded yet is rebound the moment it loads. Upstream PR candidate:
the same branch inside ``persistence.sqlite._state.holders.read_only_db_uri``.
"""

from __future__ import annotations

import functools
import importlib.abc
import os
import sys
import threading
from pathlib import Path
from typing import Callable

__layer__ = "models"

IMMUTABLE_PARAM = "&immutable=1"

#: The module whose ``read_only_db_uri`` name the store reader calls.
READER_MODULE = "persistence.sqlite._holder"

_install_lock = threading.Lock()


def needs_immutable_open(db_path) -> bool:
    """True when ``mode=ro`` cannot attach: the directory is unwritable and no ``-wal`` exists."""
    path = Path(db_path)
    directory = path.resolve().parent
    if os.access(directory, os.W_OK):
        return False
    return not Path(f"{path}-wal").exists()


def snapshot_when_unwritable(uri_for: Callable[[object], str]) -> Callable[[object], str]:
    """Wrap a ``mode=ro`` URI builder so an unwritable, checkpointed store opens ``immutable``."""
    if getattr(uri_for, "__wrapped_snapshot__", False):
        return uri_for

    @functools.wraps(uri_for)
    def _uri(db_path) -> str:
        uri = uri_for(db_path)
        return uri + IMMUTABLE_PARAM if needs_immutable_open(db_path) else uri

    _uri.__wrapped_snapshot__ = True
    return _uri


def _rebind(module) -> None:
    module.read_only_db_uri = snapshot_when_unwritable(module.read_only_db_uri)


class _RebindingLoader(importlib.abc.Loader):
    """The reader module's own loader, then the rebind, before any caller can use the module."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def create_module(self, spec):
        return self._inner.create_module(spec)

    def exec_module(self, module) -> None:
        self._inner.exec_module(module)
        _rebind(module)

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _ReaderFinder(importlib.abc.MetaPathFinder):
    """Finds nothing itself: wraps the loader the other finders return for :data:`READER_MODULE`."""

    def find_spec(self, fullname, path, target=None):
        if fullname != READER_MODULE:
            return None
        for finder in list(sys.meta_path):
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(fullname, path, target)
            if spec is not None:
                if spec.loader is not None:
                    spec.loader = _RebindingLoader(spec.loader)
                return spec
        return None


_FINDER = _ReaderFinder()


def install() -> None:
    """Rebind the store reader's ``read_only_db_uri`` now if its module is loaded, and on every later load of it
    (a reload or a fresh import after it left ``sys.modules``). Idempotent: the rebind skips a wrapped builder,
    and the finder sits on ``sys.meta_path`` once; that list is the only record of the install."""
    with _install_lock:
        module = sys.modules.get(READER_MODULE)
        if module is not None:
            _rebind(module)
        # MUTATION: return early here when the module is already loaded and
        # test_a_reloaded_reader_keeps_the_immutable_snapshot_rebind reddens.
        if _FINDER not in sys.meta_path:
            sys.meta_path.insert(0, _FINDER)
