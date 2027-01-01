"""One chat store read over a bare read-only connection, for a list that opens every agent's store at each question.

Upstream's reader tries its search tables, reads the profile's database settings and resolves the same folders several
times before the first row; a list needs none of it, so here its own reads run on a connection that only connects. It
never searches or writes. Nothing stays open after the block, so an agent's folder can be moved or deleted (Windows).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from persistence.sqlite._holder import StoreHolder

__layer__ = "models"
__all__ = ["plain_chat_store"]


class _OneConnection:
    """Upstream's ``ReadHolder`` on one connection, with its own retry and its report of a damaged file."""

    read_only = True
    _read_one, _read_all = StoreHolder._read_one, StoreHolder._read_all
    _read_retrying_ioerr, _connect = StoreHolder._read_retrying_ioerr, StoreHolder._connect_read_only

    def __init__(self, db_path: Path, wait_s: float) -> None:
        self.db_path = db_path
        self._conn = self._connect(timeout=wait_s)

    @contextmanager
    def _read_ctx(self, **_how: Any) -> Iterator[Any]:
        yield self._conn

    def flush_token_counts(self) -> bool:
        return True

    flush_for_read = flush_token_counts


@contextmanager
def plain_chat_store(db_path: Path, *, wait_s: float = 5.0) -> Iterator[Any]:
    """The store at *db_path*, which must exist, as upstream's own read-only handle over one bare connection."""

    from persistence.core.context import ProfileScope
    from persistence.sqlite._backend import SQLiteBackend

    scope = ProfileScope(db_path.parent, db_path.parent.name or "default")
    holder = _OneConnection(db_path, wait_s)
    try:
        yield SQLiteBackend.lending(scope.hermes_home_key, holder).open(scope)
    finally:
        holder._conn.close()
