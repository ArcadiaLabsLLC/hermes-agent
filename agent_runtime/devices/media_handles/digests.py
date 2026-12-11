"""The per-file digest memo: a file's handle, hashed once per (path, size, mtime_ns)."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from agent_runtime.process_state import register_process_state

from .grammar import HANDLE_PREFIX, MAX_FETCH_BYTES

__layer__ = "stores"

__all__ = ["MEMO", "DigestMemo"]


class DigestMemo:
    """(resolved path, size, mtime_ns) -> digest.

    Keyed on the stat triple and not on the path, so a REWRITTEN file mints a new handle rather than
    serving the old bytes under the old name. Unbounded in principle; bounded in practice by the scope's
    artifact cap being the only thing that fills it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._digests: dict[tuple[str, int, int], str] = {}

    def clear(self) -> None:
        with self._lock:
            self._digests.clear()

    def digest_for(self, path: Path, size: int, mtime_ns: int) -> str | None:
        key = (str(path), int(size), int(mtime_ns))
        with self._lock:
            cached = self._digests.get(key)
        if cached is not None:
            return cached
        if size > MAX_FETCH_BYTES:
            # Hashing a file nobody may fetch spends the whole read to learn a name
            # that only ever appears beside ``fetchable: false``. The size is the
            # honest thing to report, so the artifact is minted with a handle over
            # the STAT TRIPLE instead — it is stable, it is not a content address,
            # and it is never served, which is why the prefix still says what it is.
            return HANDLE_PREFIX + hashlib.sha256(
                f"oversize\x00{path}\x00{size}\x00{mtime_ns}".encode()
            ).hexdigest()
        digest = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(chunk)
        except OSError:
            return None
        value = HANDLE_PREFIX + digest.hexdigest()
        with self._lock:
            self._digests[key] = value
        return value


#: The process's one memo: a scope is derived per call, and a file unchanged since the last call keeps its hash.
MEMO = DigestMemo()
register_process_state(__name__, MEMO.clear, holds=("MEMO",))
