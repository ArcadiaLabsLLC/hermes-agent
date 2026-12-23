"""One of your phones lets another in: a code, shown once on the first one's listener for a grant.

Hermes row ``RT-FU-A-PHONE-USES-ANOTHER-PHONES-AGENTS``. A computer gets a phone's grant over the pairing the phone has
with it (``reverse_lane.offer``). Two phones share no pairing, so the phone that is asked makes a code for ONE device of
its account, on one machine and one install, and its Eternia answers the account's request with it. The other phone's
engine dials this phone's listener, pinned, and proves the code; the listener then mints the grant a computer would get
(``grants.grant_computer``) and answers its token once, on that line. No token passes through the account.

The code's verifier is held in memory, for :data:`CODE_TTL_SECONDS`, and goes at the first hello that names it, right
or wrong, and when the listener closes. A refusal never says which part was wrong.
"""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import agent_runtime.peer_calls.grants as _grants
from agent_runtime.devices import (
    answer_address_refusal, device_verifier, grant_dial_proof_from_verifier, hello_address_refusal, install_address,
    phone_account)

from .envelope import MISMATCH_INSTALL

__layer__ = "lanes"

__all__ = ["CODE_TTL_SECONDS", "Introduction", "Introductions", "ask_for_grant", "issue_grant"]

CODE_TTL_SECONDS = 120
_CLIENT_NAME = "eternia-phone-grant-request"
_DIAL_TIMEOUT = 10.0


@dataclass(frozen=True, slots=True)
class Introduction:
    """Whom one code is for, and the account signed in here when it was made. Never the code."""

    code_id: str
    verifier: str
    account_device_id: str
    install_id: str
    machine_id: str
    client_scope: str
    ends_at: float

    def __repr__(self) -> str:
        return f"Introduction(account_device_id={self.account_device_id!r})"


class Introductions:
    """The codes this phone holds, in memory: one per device of the account, the newest wins."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._held: dict[str, Introduction] = {}

    def make(self, *, account_device_id: str, install_id: str, machine_id: str, client_scope: str) -> dict[str, Any]:
        """A code for this device: ``code_id``, ``code`` and ``expires_in``. The code leaves here once."""

        code_id, code = f"int-{secrets.token_hex(16)}", secrets.token_hex(32)
        made = Introduction(code_id, device_verifier(code), account_device_id, install_id, machine_id, client_scope,
                            self._clock() + CODE_TTL_SECONDS)
        with self._lock:
            self._held = {key: held for key, held in self._held.items()
                          if held.account_device_id != account_device_id and held.ends_at > self._clock()}
            self._held[code_id] = made
        return {"code_id": code_id, "code": code, "expires_in": CODE_TTL_SECONDS}

    def proved(self, message: dict[str, Any], nonce: str, port: Any) -> Introduction | None:
        """Whom this hello's code was made for, when it is that device's own. The code is gone either way."""

        with self._lock:
            # MUTATION: ``get`` it and test_a_code_lets_one_phone_in_once's second hello is granted too.
            held = self._held.pop(str(message.get("device_id") or ""), None)
        asked = message.get("grant_request")
        if held is None or not isinstance(asked, dict):
            return None
        # Address order: the machine, then this namespace, and only then the proof.
        # MUTATION: drop any one line and that case of test_a_code_is_for_one_device_in_time is granted.
        if (hello_address_refusal(message, row_machine_id=held.machine_id) is not None
                or held.ends_at <= self._clock()
                or asked.get("install") != held.install_id
                or not _same(message.get("proof"), grant_dial_proof_from_verifier(
                    held.verifier, nonce, port=port, computer_id=held.code_id))):
            return None
        return held

    def clear(self) -> None:
        with self._lock:
            self._held.clear()


def _same(presented: Any, expected: str) -> bool:
    return isinstance(presented, str) and hmac.compare_digest(presented.encode(), expected.encode())


def issue_grant(store_root: Path | str, connection: Any, introduction: Introduction, *, own_install: str,
                phone_account_scope: _grants.PhoneAccountScope | None) -> bool:
    """Mint the grant of the device that proved its code and answer it on *connection*, once. False: nothing stands."""

    def still_signed_in() -> str | None:
        # MUTATION: answer the code's account and that same test's [account] is granted.
        return introduction.client_scope if phone_account(phone_account_scope) == introduction.client_scope else None

    try:
        credential = _grants.grant_computer(
            store_root, computer_install_id=introduction.install_id, computer_machine_id=introduction.machine_id,
            pairing_device_id=introduction.account_device_id, phone_account_scope=still_signed_in)
    except (_grants.GrantUnavailable, OSError, ValueError):
        return False
    try:
        connection.emit({"event": "grant_issued", "computer_id": credential.computer_id, "token": credential.token,
                         "level": credential.level, "install": {**install_address(), "install_id": own_install}})
    except Exception:
        # MUTATION: keep it and test_an_answer_that_does_not_arrive_leaves_no_grant finds one.
        _grants.revoke_grant(store_root, credential.computer_id)
        return False
    return True


def ask_for_grant(*, host: str, port: int, cert_fingerprint: str, machine_id: str, install_id: str, own_install: str,
                  code_id: str, code: str) -> dict[str, Any]:
    """Show *code* on the listener of the phone that made it. ``ok`` with ``computer_id``, ``token`` and ``level``, or
    ``reason``: ``certificate_rejected``, ``unreachable``, ``refused``, or whose address answered instead."""

    from agent_runtime.serve import ServeCertificatePinMismatch, ServeHelloProtocolError, ServeSocketClient

    client = ServeSocketClient(host, int(port), timeout_seconds=_DIAL_TIMEOUT, tls=True,
                               cert_fingerprint=cert_fingerprint.strip().lower())
    try:
        client.connect()
        reply = client.grant_request_hello(code_id=code_id, code=code, client=_CLIENT_NAME, install=own_install)
    except ServeCertificatePinMismatch:
        return {"ok": False, "reason": "certificate_rejected"}
    except ServeHelloProtocolError:
        return {"ok": False, "reason": "refused"}
    except (OSError, ValueError):
        return {"ok": False, "reason": "unreachable"}
    finally:
        client.close()
    if not isinstance(reply, dict) or reply.get("event") != "grant_issued":
        return {"ok": False, "reason": "refused"}
    install = reply.get("install") if isinstance(reply.get("install"), dict) else {}
    address = answer_address_refusal(reply, expect_machine_id=machine_id)
    if address is None and install.get("install_id") != install_id:
        address = MISMATCH_INSTALL
    if address is not None:
        return {"ok": False, "reason": address}
    return {"ok": True, **{key: reply.get(key) for key in ("computer_id", "token", "level")}}
