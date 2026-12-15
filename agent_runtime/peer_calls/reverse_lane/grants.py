"""The phone's grants: which paired computer may drive this phone's engine, and how much.

``<store_root>/gateway/reverse_grants.json``, one row per granted computer. A row holds
the verified phone account digest at issuance (missing or invalid means no access),
the grant LEVEL (one value, ``account``: the phone's own Eternia grants only a computer it proved is
on the phone's account, answered by ``call_authorization.paired_device_answers``; a row still holding
the retired ``look`` or ``chat`` reads as no grant, so its computer's next hello is refused, with no
store migration), the computer's id on this phone, the VERIFIER of the credential the phone
minted for it (``sha256(token)``; the token itself leaves once, to the computer, and is
never stored here), and the pairing it is bound to: the computer's install id and the
device id this phone holds on that computer. A dial under a different pairing finds no
grant, so a re-pair starts with none (review w1118a.79).

The grant row ``MC-PHONE-DRIVEN-A-PHONE-LETS-A-PAIRED-COMPUTER-USE-ITS-AGENTS`` builds the
offer, the accept and the switch on top of :func:`grant_computer` and :func:`revoke_grant`.
"""

from __future__ import annotations

import hmac
import secrets
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from agent_runtime.vocabulary import COMPUTER_GRANT_ACCOUNT, COMPUTER_GRANTS
from agent_runtime.vocabulary import now_iso
from agent_runtime.devices import clean_machine_id, decode_client_scope
from agent_runtime.devices import gateway_dir
from agent_runtime.devices import device_verifier, grant_dial_proof_from_verifier, reverse_proof_from_verifier
from agent_runtime.store import read_json_object as _read_json
from agent_runtime.store import store_lock as _file_lock
from agent_runtime.store import write_secure_json as _write_secure

__layer__ = "stores"

__all__ = [
    "ComputerBinding",
    "GrantUnavailable",
    "PhoneAccountScope",
    "bind_computer",
    "phone_account",
    "GRANT_ACCOUNT",
    "GRANT_LEVELS",
    "REVERSE_GRANTS_FILENAME",
    "ReverseGrant",
    "ReverseGrantCredential",
    "add_revoke_listener",
    "grant_computer",
    "grant_for_install",
    "list_grants",
    "lookup_grant",
    "revoke_grant",
    "revoke_install_grants",
    "verify_dial_proof",
    "verify_lane_proof",
]

#: A computer on the phone's own account: everything a console-tier paired device is answered.
GRANT_ACCOUNT = COMPUTER_GRANT_ACCOUNT
GRANT_LEVELS: tuple[str, ...] = COMPUTER_GRANTS

REVERSE_GRANTS_FILENAME = "reverse_grants.json"
_CONTRACT = 1
_ID_LIMIT = 128


@dataclass(frozen=True, slots=True)
class ReverseGrant:
    """One granted computer, as this phone holds it. No secret: the verifier has no field."""

    computer_id: str
    level: str
    computer_install_id: str
    pairing_device_id: str
    client_scope: str
    created_at: str
    #: The computer's machine id, from the phone's account record at the grant: the computer's lane
    #: hello must name it before its proof is read, and the phone's dials check the computer's answer
    #: names it. A row without one (granted before the binding) is no grant (no legacy).
    machine_id: str = ""


@dataclass(frozen=True, slots=True)
class ReverseGrantCredential:
    """What :func:`grant_computer` hands back ONCE: the computer's id and its token."""

    computer_id: str
    token: str
    level: str

    def __repr__(self) -> str:  # the token never reaches a log through a repr
        return f"ReverseGrantCredential(computer_id={self.computer_id!r}, level={self.level!r})"


_listeners: list[Callable[[list[str]], None]] = []
_listeners_lock = threading.Lock()


def add_revoke_listener(listener: Callable[[list[str]], None]) -> Callable[[], None]:
    """Be told the computer ids whose grants were just deleted; returns the remover.

    The serve's reverse lanes listen, so a grant turned off closes its open lane at once.
    """

    with _listeners_lock:
        _listeners.append(listener)

    def remove() -> None:
        with _listeners_lock:
            if listener in _listeners:
                _listeners.remove(listener)

    return remove


def _notify(revoked: list[str]) -> None:
    if not revoked:
        return
    with _listeners_lock:
        listeners = list(_listeners)
    for listener in listeners:
        try:
            listener(list(revoked))
        except Exception:
            pass


def _path(store_root: Path | str) -> Path:
    return gateway_dir(store_root) / REVERSE_GRANTS_FILENAME


def _lock(store_root: Path | str):
    return _file_lock(gateway_dir(store_root) / "reverse_grants.lock")


def _rows(store_root: Path | str) -> dict[str, dict[str, Any]]:
    payload = _read_json(_path(store_root))
    rows = payload.get("grants") if isinstance(payload, dict) else None
    return {str(k): v for k, v in rows.items() if isinstance(v, dict)} if isinstance(rows, dict) else {}


def _write(store_root: Path | str, rows: dict[str, dict[str, Any]]) -> None:
    path = _path(store_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_secure(path, {"contract": _CONTRACT, "grants": rows})


def _grant_row(computer_id: str, row: dict[str, Any]) -> ReverseGrant | None:
    scope = decode_client_scope(row.get("client_scope"))
    if scope is None:
        return None
    level = row.get("level")
    install = str(row.get("computer_install_id") or "").strip()
    pairing = str(row.get("pairing_device_id") or "").strip()
    machine = clean_machine_id(row.get("machine_id"))
    if level not in GRANT_LEVELS or not install or not pairing or not row.get("verifier") or machine is None:
        return None
    return ReverseGrant(computer_id=computer_id, client_scope=scope, level=str(level), computer_install_id=install,
                        pairing_device_id=pairing, created_at=str(row.get("created_at") or ""),
                        machine_id=machine)


def _grant_id_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text or len(text) > _ID_LIMIT or not text.isprintable() or "|" in text:
        raise ValueError(f"not a usable id: {text!r}")
    return text


PhoneAccountScope = Callable[[], str | None]


def phone_account(source: PhoneAccountScope | None) -> str | None:
    """Only the embedded host knows the phone's signed-in chat account. Never use a wire value."""
    try:
        return decode_client_scope(source()) if source is not None else None
    except Exception:
        # The native account bridge can disappear on sign-out or shutdown.
        return None


@dataclass(frozen=True, slots=True)
class ComputerBinding:
    """A proved grant, pinned to the issuing store and the host's live account."""

    root: Path
    grant: ReverseGrant
    account: PhoneAccountScope

    def scope_for(self, computer_id: str | None, level: str | None) -> str | None:
        if self.grant.computer_id != computer_id or self.grant.level != level or not self.current():
            return None
        return self.grant.client_scope

    def current(self) -> bool:
        return (phone_account(self.account) == self.grant.client_scope
                and lookup_grant(self.root, self.grant.computer_id) == self.grant)


def bind_computer(root: Path | str, grant: ReverseGrant | None,
                  account: PhoneAccountScope | None) -> ComputerBinding | None:
    if account is None or grant is None or phone_account(account) != grant.client_scope:
        return None
    return ComputerBinding(Path(root), grant, account)


class GrantUnavailable(ValueError):
    """The signed-in account or the grant to replace changed before issuance."""


def grant_computer(store_root: Path | str, *, computer_install_id: str, pairing_device_id: str,
                   computer_machine_id: str, phone_account_scope: PhoneAccountScope | None,
                   level: str = GRANT_ACCOUNT, replacing: ReverseGrant | None = None) -> ReverseGrantCredential:
    """Grant the computer this phone is paired with as ``pairing_device_id``; mint its credential.

    One grant per computer install: a new grant replaces the old one, whose credential stops
    verifying at once.
    """

    if level not in GRANT_LEVELS:
        raise ValueError(f"grant level must be one of {GRANT_LEVELS}, not {level!r}")
    install = _grant_id_text(computer_install_id)
    pairing = _grant_id_text(pairing_device_id)
    machine = clean_machine_id(computer_machine_id)
    if machine is None:
        raise ValueError(f"not a machine id: {computer_machine_id!r}")
    computer_id = f"cmp-{secrets.token_hex(8)}"
    token = secrets.token_hex(32)
    with _lock(store_root):
        # The host may sign out while this worker waits for another writer.
        scope = phone_account(phone_account_scope)
        if scope is None:
            raise GrantUnavailable("device_account_unbound")
        rows = _rows(store_root)
        if replacing is not None:
            old = _grant_row(replacing.computer_id, rows.get(replacing.computer_id, {}))
            if old != replacing or replacing.client_scope != scope:
                raise GrantUnavailable("no_grant")
        replaced = [cid for cid, row in rows.items() if row.get("computer_install_id") == install]
        for cid in replaced:
            rows.pop(cid, None)
        rows[computer_id] = {"level": level, "client_scope": scope, "computer_install_id": install, "pairing_device_id": pairing,
                             "machine_id": machine, "verifier": device_verifier(token), "created_at": now_iso()}
        _write(store_root, rows)
    _notify(replaced)
    return ReverseGrantCredential(computer_id=computer_id, token=token, level=level)


def revoke_grant(store_root: Path | str, computer_id: str) -> bool:
    """Delete one grant. Its lanes close (the listeners). True when there was one."""

    computer_id = str(computer_id or "").strip()
    with _lock(store_root):
        rows = _rows(store_root)
        existed = rows.pop(computer_id, None) is not None
        if existed:
            _write(store_root, rows)
    if existed:
        _notify([computer_id])
    return existed


def revoke_install_grants(store_root: Path | str, computer_install_id: str) -> list[str]:
    """Delete every grant for one computer install (it unpaired us). Returns the ids."""

    install = str(computer_install_id or "").strip()
    with _lock(store_root):
        rows = _rows(store_root)
        gone = [cid for cid, row in rows.items() if row.get("computer_install_id") == install]
        for cid in gone:
            rows.pop(cid, None)
        if gone:
            _write(store_root, rows)
    _notify(gone)
    return gone


def list_grants(store_root: Path | str) -> list[ReverseGrant]:
    grants = (_grant_row(cid, row) for cid, row in _rows(store_root).items())
    return sorted((g for g in grants if g is not None), key=lambda g: g.computer_id)


def grant_for_install(store_root: Path | str, computer_install_id: str) -> ReverseGrant | None:
    install = str(computer_install_id or "").strip()
    return next((g for g in list_grants(store_root) if g.computer_install_id == install), None)


def lookup_grant(store_root: Path | str, computer_id: Any) -> ReverseGrant | None:
    """One grant by computer id, WITHOUT its proof: the lane hello's address check reads it first."""

    computer_id = str(computer_id or "").strip()
    row = _rows(store_root).get(computer_id) if computer_id and len(computer_id) <= _ID_LIMIT else None
    return _grant_row(computer_id, row) if isinstance(row, dict) else None


def verify_lane_proof(store_root: Path | str, computer_id: Any, presented: Any, nonce: str, *,
                      lane_id: str) -> ReverseGrant | None:
    """Constant-time check of a granted computer's hello over a lane. ``None`` refuses.

    Fails closed on every missing input, like ``serve_gateway_auth.verify_device_proof``.
    """

    computer_id = str(computer_id or "").strip()
    if not computer_id or len(computer_id) > _ID_LIMIT or not nonce or not lane_id:
        return None
    if not isinstance(presented, str) or not presented.strip():
        return None
    row = _rows(store_root).get(computer_id)
    grant = _grant_row(computer_id, row) if isinstance(row, dict) else None
    if grant is None:
        return None
    expected = reverse_proof_from_verifier(str(row["verifier"]), nonce, lane_id=lane_id, device_id=computer_id)
    if not hmac.compare_digest(presented.strip().lower().encode("utf-8", "replace"), expected.encode("ascii")):
        return None
    return grant


def verify_dial_proof(store_root: Path | str, computer_id: Any, presented: Any, nonce: str, *,
                      port: Any) -> ReverseGrant | None:
    """Constant-time check of a granted computer's hello on this phone's listener. ``None`` refuses.

    The port is the listener's own (``agent_runtime.peer_calls.pair_call.listener``). Fails closed on every missing
    input, like :func:`verify_lane_proof`.
    """

    computer_id = str(computer_id or "").strip()
    if not computer_id or len(computer_id) > _ID_LIMIT or not nonce or type(port) is not int:
        return None
    if not isinstance(presented, str) or not presented.strip():
        return None
    row = _rows(store_root).get(computer_id)
    grant = _grant_row(computer_id, row) if isinstance(row, dict) else None
    if grant is None:
        return None
    expected = grant_dial_proof_from_verifier(str(row["verifier"]), nonce, port=port, computer_id=computer_id)
    if not hmac.compare_digest(presented.strip().lower().encode("utf-8", "replace"), expected.encode("ascii")):
        return None
    return grant
