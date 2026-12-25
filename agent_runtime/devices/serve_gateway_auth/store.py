"""The two gateway credential files: their paths, decode, read, write and the store lock.

Part of the :mod:`agent_runtime.devices.serve_gateway_auth` layout; the package docstring is the design.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL, DEVICE_KIND_DEVICE, DEVICE_KINDS, TIER_CONSOLE
from ..hello_address import clean_machine_id
from agent_runtime.devices.locations import gateway_dir
from agent_runtime.secret_files import read_json_object as _read_json
from agent_runtime.secret_files import store_lock as _file_lock
from agent_runtime.secret_files import write_secure_json as _write_secure
from .records import DEVICE_STORE_CONTRACT, DEVICE_STORE_FILENAME, PAIRING_STORE_FILENAME, DeviceRecord, clean_bound_instances

__layer__ = "stores"


# ── paths ────────────────────────────────────────────────────────────────────


def device_store_path(store_root: Path | str) -> Path:
    return gateway_dir(store_root) / DEVICE_STORE_FILENAME


def pairing_store_path(store_root: Path | str) -> Path:
    return gateway_dir(store_root) / PAIRING_STORE_FILENAME


def decode_client_scope(value: Any) -> str | None:
    from agent_runtime.chats import ConversationOwnerError, client_scope

    try:
        return client_scope(value)
    except ConversationOwnerError:
        return None


def phone_account(source: Callable[[], str | None] | None) -> str | None:
    """The phone's signed-in chat account, read from *source*, which only the embedded host holds; never a wire value."""
    try:
        return decode_client_scope(source()) if source is not None else None
    except Exception:
        # The native account bridge can disappear on sign-out or shutdown.
        return None


def clean_name(value: Any) -> str:
    """Printable, single-line, bounded — the rule ``install_roots.install_identity`` states.

    Not imported from there: that one is capped for a GREETING FRAME's budget
    and this one names a row in a device list. The rule happens to be the same
    today; tying them would mean a change to one silently retunes the other.
    """

    text = str(value or "").strip()
    if not text:
        return ""
    text = "".join(ch for ch in text if ch.isprintable())
    return " ".join(text.split())[:64].strip()


def decode_device(row: Any) -> DeviceRecord | None:
    if not isinstance(row, dict):
        return None
    device_id = str(row.get("device_id") or "").strip()
    if not device_id:
        return None
    tier = str(row.get("tier") or "").strip()
    # Every pairing writes ``console``, the one level a device holds (hermes row
    # RT-FU-HERMES-PAIRS-A-DEVICE-ONLY-AT-FULL-CONTROL-WITH-NO-VIEW-ONLY-LEVEL). A row holding any other
    # word — the retired view-only ``read``, a typo, a downgrade — is no device: it is refused at the
    # handshake and its holder pairs again. Never read as ``console``: that is how a typo widens a door.
    # MUTATION: decode a non-console row as ``read`` (the old least-privilege rule) and
    # test_a_stored_device_that_is_not_full_control_is_no_device reddens.
    if tier != TIER_CONSOLE:
        return None
    return DeviceRecord(
        device_id=device_id,
        name=str(row.get("name") or device_id),
        tier=tier,
        created_at=str(row.get("created_at") or ""),
        last_seen=(str(row["last_seen"]) if row.get("last_seen") else None),
        revoked=bool(row.get("revoked")),
        revoked_at=(str(row["revoked_at"]) if row.get("revoked_at") else None),
        # Absent reads as ``None`` — "never expires" — so every row written by a
        # build that predates S2 keeps working exactly as it did. That is the
        # whole migration: there is no rewrite pass and no contract bump,
        # because the only new fact has a legal absent value.
        expires_at=(str(row["expires_at"]) if row.get("expires_at") else None),
        account_device_id=(
            str(row["account_device_id"]) if row.get("account_device_id") else None
        ),
        # Both absent on every row written before RL-23, and absent reads as
        # "nobody said" — the same migration story ``expires_at`` has: a new
        # fact with a legal empty value needs no rewrite pass and no contract
        # bump.
        revoked_reason=(
            str(row["revoked_reason"]) if row.get("revoked_reason") else None
        ),
        superseded_by=(str(row["superseded_by"]) if row.get("superseded_by") else None),
        # Absent reads ``device`` (every row before the rule); a word this build does not know
        # reads ``channel`` — the NARROWER kind — for the unknown-tier rule's reason.
        kind=_decode_kind(row.get("kind")),
        bound_instances=clean_bound_instances(row.get("bound_instances")),
        client_scope=decode_client_scope(row.get("client_scope")),
        machine_id=clean_machine_id(row.get("machine_id")),
    )


def _decode_kind(value: Any) -> str:
    if value in (None, ""):
        return DEVICE_KIND_DEVICE
    return value if value in DEVICE_KINDS else DEVICE_KIND_CHANNEL


def read_devices(store_root: Path | str) -> dict[str, Any]:
    payload = _read_json(device_store_path(store_root))
    rows = payload.get("devices")
    return dict(rows) if isinstance(rows, dict) else {}


def write_devices(store_root: Path | str, rows: dict[str, Any]) -> None:
    _write_device_store(store_root, rows, read_removed_here(store_root))


def read_removed_here(store_root: Path | str) -> list[dict[str, Any]]:
    """The devices a person removed on this computer (:mod:`.removed_here`)."""

    held = _read_json(device_store_path(store_root)).get("removed_here")
    return [entry for entry in held if isinstance(entry, dict)] if isinstance(held, list) else []


def write_removed_here(store_root: Path | str, removed: list[dict[str, Any]]) -> None:
    _write_device_store(store_root, read_devices(store_root), removed)


def _write_device_store(store_root: Path | str, rows: dict[str, Any], removed: list[dict[str, Any]]) -> None:
    _write_secure(
        device_store_path(store_root),
        {"contract": DEVICE_STORE_CONTRACT, "devices": rows, **({"removed_here": removed} if removed else {})},
    )


def read_pairing(store_root: Path | str) -> dict[str, Any]:
    payload = _read_json(pairing_store_path(store_root))
    payload.setdefault("pending", {})
    if not isinstance(payload["pending"], dict):
        payload["pending"] = {}
    return payload


def write_pairing(store_root: Path | str, state: dict[str, Any]) -> None:
    state["contract"] = DEVICE_STORE_CONTRACT
    _write_secure(pairing_store_path(store_root), state)


# The bodies live in ``store_file_io`` (one authority) — the JSON read, the
# atomic 0600 write, the cross-process lock, the UTC stamp and the ACL
# narrowing, including the "this IS the transport slice that introduces the
# exposure" rationale that used to sit on the ACL helper here. Stage 6's
# ``gateway_peers`` is the second importer and is why the last four moved: two
# credential stores in one directory each restated the same write.
# ``read_pairing`` / ``write_pairing`` / ``store_lock`` are PUBLIC since the
# gateway_peers split (layout sheet §3): ``gateway_peers.ceremony`` spends all
# three, and a private name read from another module is a door nobody owns.


def store_lock(store_root: Path | str, *, timeout_seconds: float = 10.0):
    """This root's gateway-directory lock. ONE lock file, both ceremonies.

    ``devices.lock`` is shared with ``gateway_peers`` rather than split per
    store, and deliberately: both ceremonies read-modify-write the SAME
    ``pairing.json`` (one pending map, one lockout, one cap — see
    ``gateway_pairing_codes``), so two lock files would be two names for a
    mutual exclusion that has to be one. The filename is historical; the scope
    it protects is the directory.

    Since R-D27 it REFUSES at ``timeout_seconds`` — ``HarnessLockUnavailable``,
    on every platform — instead of proceeding unlocked, so each caller catches
    it beside the ``OSError`` it already turned into a typed ``StoreRefusal``.
    The two best-effort writers (:func:`note_device_seen` and
    ``gateway_peers._touch_cache``) catch ``Exception`` and were already covered.
    """

    return _file_lock(
        gateway_dir(store_root) / "devices.lock", timeout_seconds=timeout_seconds
    )
