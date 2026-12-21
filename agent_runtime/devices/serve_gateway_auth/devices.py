"""The paired-device rows: list, look up, verify a hello's proof, note seen, revoke.

Part of the :mod:`agent_runtime.devices.serve_gateway_auth` layout; the package docstring is the design.
"""

from __future__ import annotations

import hmac
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import iso_stamp as _iso
from agent_runtime.vocabulary import HarnessLockUnavailable
from agent_runtime.vocabulary import os_error_reason as _os_reason
from .proof import proof_from_verifier
from .records import (
    AUTH_BAD_PROOF,
    AUTH_EXPIRED,
    AUTH_MALFORMED,
    AUTH_OK,
    AUTH_REVOKED,
    AUTH_UNKNOWN_DEVICE,
    DeviceAuth,
    DeviceRecord,
    StoreRefusal,
)
from .store import decode_device, read_devices, store_lock, write_devices

__layer__ = "stores"


# ── device store: reads ──────────────────────────────────────────────────────


def list_devices(store_root: Path | str) -> list[DeviceRecord]:
    """Every paired device, oldest first. A revoke deletes its row, so a row still marked revoked
    is one written before that rule; it is listed as it reads."""

    rows = read_devices(store_root)
    records = [record for record in (decode_device(row) for row in rows.values()) if record]
    records.sort(key=lambda record: (record.created_at, record.device_id))
    return records


def lookup_device(store_root: Path | str, device_id: str) -> DeviceRecord | None:
    """One device by id, or ``None``. Never raises; never returns a secret."""

    device_id = str(device_id or "").strip()
    if not device_id:
        return None
    row = read_devices(store_root).get(device_id)
    return decode_device(row) if isinstance(row, dict) else None


def check_proof(
    rows: Any, decode: Any, verifier_key: str, prove: Any, raw_id: Any, presented: Any, nonce: str
) -> tuple[str, str | None, Any]:
    """The one proof ladder a device hello and a peer hello climb: ``(step, id, record)``.

    Fails CLOSED, always: no store, an unknown id, an empty nonce or a non-string proof is a
    refusal, never a degrade, because the ladder is reachable by an unauthenticated caller on a
    listener bound beyond loopback. The steps are distinguished here and collapsed on the wire, so
    a caller cannot learn whether an id exists. ``prove(verifier, id)`` is the hello's HMAC.
    """

    ident = str(raw_id or "").strip()
    if not ident or len(ident) > 128:
        return "malformed", None, None
    if not isinstance(presented, str) or not presented.strip() or not nonce:
        return "malformed", ident, None
    row = rows().get(ident)
    record = decode(row) if isinstance(row, dict) else None
    verifier = str(row.get(verifier_key) or "").strip() if record is not None else ""
    if not verifier:
        return "unknown", ident, None
    # BYTES, never str: ``hmac.compare_digest`` RAISES TypeError on a non-ASCII str, and
    # ``presented`` is attacker-controlled; encoding first makes a hostile proof merely wrong.
    if not hmac.compare_digest(
        presented.strip().lower().encode("utf-8", "replace"), prove(verifier, ident).encode("ascii")
    ):
        return "bad_proof", ident, None
    # Revocation, then expiry, only AFTER the proof: checked first they would let a caller holding
    # nothing probe which ids are revoked or lapsed. A row that is both reports revoked, because an
    # operator's decision outranks a clock.
    if getattr(record, "revoked", False):  # a peer-call grant has neither: deleting it is its revoke
        return "revoked", ident, record
    if getattr(record, "expired", False):
        return "expired", ident, record
    return "ok", ident, record


_DEVICE_OUTCOMES = {"malformed": AUTH_MALFORMED, "unknown": AUTH_UNKNOWN_DEVICE, "bad_proof": AUTH_BAD_PROOF,
                    "revoked": AUTH_REVOKED, "expired": AUTH_EXPIRED, "ok": AUTH_OK}


def verify_device_proof(
    store_root: Path | str,
    device_id: Any,
    presented: Any,
    nonce: str,
    *,
    port: int,
) -> DeviceAuth:
    """Constant-time check of a device hello's proof (:func:`check_proof`). Fails CLOSED, always."""

    step, ident, record = check_proof(
        lambda: read_devices(store_root), decode_device, "verifier",
        lambda verifier, ident: proof_from_verifier(verifier, nonce, port=port, device_id=ident),
        device_id, presented, nonce,
    )
    return DeviceAuth(outcome=_DEVICE_OUTCOMES[step], device_id=ident, record=record)


# ── device store: writes ─────────────────────────────────────────────────────


def note_device_seen(
    store_root: Path | str, device_id: str, *, now: float | None = None
) -> None:
    """Stamp ``last_seen``. Best effort, and never in the handshake's way.

    Bookkeeping must not be the thing that fails an authentication: every error
    is swallowed, because a device whose proof verified has authenticated
    whether or not this write lands.
    """

    device_id = str(device_id or "").strip()
    if not device_id:
        return
    stamp = _iso(now)
    try:
        with store_lock(store_root):
            rows = read_devices(store_root)
            row = rows.get(device_id)
            if not isinstance(row, dict):
                return
            row["last_seen"] = stamp
            write_devices(store_root, rows)
    except Exception:
        return


def revoke_device(
    store_root: Path | str, device_id: str, *, now: float | None = None
) -> DeviceRecord | StoreRefusal:
    """Revoke a device: its row is deleted in this write, so its next hello is refused as unknown.
    Answers the row as it was, marked revoked."""

    device_id = str(device_id or "").strip()
    if not device_id:
        return StoreRefusal("invalid_device_id", "a device id is required")
    try:
        with store_lock(store_root):
            rows = read_devices(store_root)
            row = rows.get(device_id)
            if not isinstance(row, dict):
                return StoreRefusal(
                    "unknown_device", f"no device {device_id!r} is paired with this root"
                )
            del rows[device_id]
            write_devices(store_root, rows)
            record = decode_device({**row, "revoked": True, "revoked_at": row.get("revoked_at") or _iso(now)})
            if record is None:  # pragma: no cover - a row we just wrote
                return StoreRefusal("store_corrupt", "the device row will not decode")
            return record
    except (OSError, HarnessLockUnavailable) as exc:
        return StoreRefusal(_os_reason(exc), str(exc))
