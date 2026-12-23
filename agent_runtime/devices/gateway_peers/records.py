"""Reading the trust file: every paired install's record, and one by install id. Never a secret.

The lowest module that reads ``peers.json``: the cache, the trust writes, the ceremony and the dial all read
through it, so none of them imports another to read a record.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.secret_files import read_json_object as _read_json

from ..hello_address import clean_machine_id
from .models import PeerRecord, _clean_fingerprint, clean_endpoints, peer_store_path

__layer__ = "stores"

__all__ = ["list_peers", "lookup_peer"]


def list_peers(store_root: Path | str) -> list[PeerRecord]:
    """Every paired install, revoked ones included, oldest first.

    Revoked rows are KEPT and shown, for ``list_devices``' reason: a revocation
    that deleted the row would make "never paired" and "thrown out" the same
    answer, and the second is the one an operator auditing a decommissioned
    machine needs.
    """

    rows = _read_peers(store_root)
    records = [record for record in (_decode_peer(row) for row in rows.values()) if record]
    records.sort(key=lambda record: (record.approved_at, record.peer_install_id))
    return records


def lookup_peer(store_root: Path | str, peer_install_id: str) -> PeerRecord | None:
    """One peer by install id, or ``None``. Never raises; never returns a secret."""

    peer_install_id = str(peer_install_id or "").strip()
    if not peer_install_id:
        return None
    row = _read_peers(store_root).get(peer_install_id)
    return _decode_peer(row) if isinstance(row, dict) else None


def stored_peer_verifier(store_root: Path | str, peer_install_id: str) -> str | None:
    """The verifier this install stored for one peer, or ``None``: what a dial proves itself with."""

    row = _read_peers(store_root).get(peer_install_id)
    verifier = row.get("secret_verifier") if isinstance(row, dict) else None
    return str(verifier) if verifier else None


def _decode_peer(row: Any) -> PeerRecord | None:
    if not isinstance(row, dict):
        return None
    peer_install_id = str(row.get("peer_install_id") or "").strip()
    # A row without ``expires_at`` was written before S2: it is not read, and that pairing re-pairs.
    if not peer_install_id or "expires_at" not in row:
        return None
    return PeerRecord(
        peer_install_id=peer_install_id,
        display_name=str(row.get("display_name") or peer_install_id),
        endpoints=clean_endpoints(row.get("endpoints")),
        cert_fingerprint=_clean_fingerprint(row.get("cert_fingerprint")),
        approved_at=str(row.get("approved_at") or ""),
        revoked=bool(row.get("revoked")),
        revoked_at=(str(row["revoked_at"]) if row.get("revoked_at") else None),
        expires_at=(str(row["expires_at"]) if row["expires_at"] else None),
        machine_id=clean_machine_id(row.get("machine_id")),
        account_device_id=(str(row["account_device_id"]) if row.get("account_device_id") else None),
    )


def _read_peers(store_root: Path | str) -> dict[str, Any]:
    payload = _read_json(peer_store_path(store_root))
    rows = payload.get("peers")
    return dict(rows) if isinstance(rows, dict) else {}
