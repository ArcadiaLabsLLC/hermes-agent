"""The published serve record shared by discovery and the owning socket lock."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_runtime.serve.registry.serve_files import OWNER_STATE_ABSENT, OWNER_STATE_MALFORMED, OWNER_STATE_UNREADABLE, SOCKET_OWNER_FILENAME

__layer__ = "stores"
__all__ = ["read_owner_record", "read_socket_owner", "socket_owner_path"]

def socket_owner_path(store_root: Path | str) -> Path:
    return Path(store_root) / SOCKET_OWNER_FILENAME


def read_socket_owner(store_root: Path | str) -> dict[str, Any]:
    """Advisory only. The owner lock and authenticated hello prove ownership."""
    record, _ = read_owner_record(socket_owner_path(store_root))
    if not record:
        return {}
    return {**record, "namespace": str(record.get("namespace") or "")}


def read_owner_record(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """``(record, None)`` when it parsed, ``(None, OWNER_STATE_*)`` when not.

    The reason word is the whole difference from :func:`read_socket_owner`,
    which collapses "no file" and "half a file" into the same ``{}``. That
    collapse is fine for discovery — either way there is no port to dial — and
    is exactly wrong for the lock, which has to be able to LOG that it took a
    lane while a corrupt sidecar sat beside it. One reader, two callers, so the
    parse rules cannot drift.
    """

    try:
        raw = path.read_bytes().decode("utf-8", "replace")
    except FileNotFoundError:
        return None, OWNER_STATE_ABSENT
    except OSError:
        return None, OWNER_STATE_UNREADABLE
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None, OWNER_STATE_MALFORMED
    if not isinstance(parsed, dict):
        return None, OWNER_STATE_MALFORMED
    return parsed, None
