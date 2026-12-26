"""Whether a paired caller's row still stands: the two credential stores, read again only when their file changed.

A hello reads the stores fresh; this is the read for everything after it (each call, each notice), so it costs one
``stat``. A lapsed row stands until its caller's next hello, which refuses it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Callable

from agent_runtime.vocabulary import register_process_state

from .gateway_peers import PeerRecord, list_peers, peer_store_path
from .serve_gateway_auth import DeviceRecord, device_store_path, list_devices

__layer__ = "stores"

__all__ = ["credential_stands", "current_device", "current_peer", "device_note", "noted_device_is_gone", "unreadable_store"]

#: Each store file's rows by id, beside the stamp they were read under. Records, so no verifier is held here.
_READ: dict[str, tuple[tuple[int, int, int], dict[str, Any]]] = {}

register_process_state(__name__, _READ.clear, holds=("_READ",))


def _rows(path: Path, read: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        stat = path.stat()
    except OSError:
        return {}
    stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
    held = _READ.get(str(path))
    if held is None or held[0] != stamp:
        # The stamp is older than the read, so a write in between is read again at the next ask.
        held = (stamp, read())
        # A read that failed answers no rows: it refuses this call and is not kept for the next.
        if held[1]:
            _READ[str(path)] = held
    return held[1]


def current_device(store_root: Path | str, device_id: str | None) -> DeviceRecord | None:
    """The device's row as it is now, or ``None``."""

    rows = _rows(device_store_path(store_root), lambda: {row.device_id: row for row in list_devices(store_root)})
    return rows.get(str(device_id or "").strip())


def current_peer(store_root: Path | str, peer_install_id: str | None) -> PeerRecord | None:
    """The paired install's row as it is now, or ``None``."""

    rows = _rows(peer_store_path(store_root), lambda: {row.peer_install_id: row for row in list_peers(store_root)})
    return rows.get(str(peer_install_id or "").strip())


def credential_stands(store_root: Path | str, *, device_id: str | None = None,
                      peer_install_id: str | None = None) -> bool:
    """Whether every id named still has its row, not revoked. A caller that named none has no row to lose."""

    rows = []
    if device_id is not None:
        rows.append(current_device(store_root, device_id))
    if peer_install_id is not None:
        rows.append(current_peer(store_root, peer_install_id))
    return all(row is not None and not row.revoked for row in rows)


def unreadable_store(path: Path, key: str) -> bool:
    """Whether *path* is there but does not read as this store. The lenient reads answer such a file as empty."""

    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return False
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return True
    return not isinstance(payload, dict) or not isinstance(payload.get(key, {}), dict)


def device_note(store_root: Path | str, device_id: str) -> dict[str, str]:
    """How something that outlives a call names the device that set it: its row, and the account's name for it, which
    stays the same when the device pairs again."""

    row = current_device(store_root, device_id)
    account = row.account_device_id if row is not None else None
    return {"device_id": device_id, **({"account_device_id": account} if account else {})}


def noted_device_is_gone(store_root: Path | str, note: Mapping[str, str]) -> bool:
    """Whether the device a :func:`device_note` names was removed. A device that paired again is not gone, and a store
    that does not read says nothing."""

    if credential_stands(store_root, device_id=note.get("device_id") or ""):
        return False
    path, account = device_store_path(store_root), note.get("account_device_id")
    try:
        # MUTATION: skip this and test_what_a_removed_device_set calls every device gone while the store does not read.
        if unreadable_store(path, "devices"):
            return False
    except OSError:
        return False
    # MUTATION: skip this and test_what_a_removed_device_set calls a phone that paired again gone.
    return not account or not any(row.account_device_id == account and not row.revoked for row in list_devices(store_root))
