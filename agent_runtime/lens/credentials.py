"""Lens source credentials: opaque references resolved from a fork-owned 0600 file.

Launcher plan ``EterniaLauncher/docs/companion/subsystems/MONITORING_CREDENTIALS_SEPARATION_2026-10-15.md``
S2 as amended by the owner ruling of 2026-10-18 (``RT-LENS-CREDENTIAL-PREVIEW``),
and Lens plan W12:

* A manifest names a credential by ``credential_ref`` only; the bytes live in ONE
  fork-owned file, ``<head home>/lens/credentials.json``, written 0600
  (:func:`credentials_path`). They are NOT in the hermes credential pool: upstream's
  dashboard lists every pool slice with a token preview, and the Lens ruling is
  write-only — set / not set / rotated, never any part of the value.
* Each row belongs to exactly one monitor owner. Every read and write takes that
  owner explicitly, including the poller and the ingress listener. The operator-only
  credentials and each account have separate namespaces. The runtime head home
  is resolved at call time through ``lens_root()`` so tools and the serve see the same file.
* Write-only from the outside: :func:`set_credential` writes, :func:`credential_status`
  reports set / rotated-at, and only :func:`resolve_credential` returns the value —
  to a source, per read, in-process. Nothing here logs, returns or stores a value
  anywhere else, and :class:`LensCredential` never prints it.
* **A credential is saved for ONE address and is only ever sent there**
  (``RT-LENS-CREDENTIAL-NOT-BOUND-TO-A-HOST``). Its row records ``host`` — scheme, name and
  port (:func:`credential_host`) — and BOTH readers of a row (:func:`resolve_credential`,
  :func:`credential_status`) take the address the caller is about to use and answer through
  one predicate (:func:`_saved_for`): a different address is :attr:`CredentialRefusal.HOST_MISMATCH`,
  never the value. The address is never the request's word: ``runtime.lens.credential.set``
  reads it off the monitors that name the ref (:func:`sign_in_host`). An ingress route's
  secret is saved for no address (``host=None``) and only the door reads it.
  A row saved for no address reads as not signed in for every address.
* **A name holds one sign-in PER ADDRESS** (``RT-LENS-UPDATE-MOVED-SITE-CANNOT-SIGN-IN-BEFORE-SEAL``,
  ruled 2026-11-15). Each owner holds one list of rows per ref, one per address, so the draft
  of a monitor's next revision that moves a source to another site is signed in BEFORE Seal
  while the sealed revision keeps reading with the sign-in made for its own site. Which address
  a save is for is still the store's word: ``runtime.lens.credential.set`` names a monitor and
  which of its two manifests (:class:`SignInRevision`), and :func:`revision_manifest` hands
  :func:`sign_in_host` that one manifest; with neither it reads that owner's live manifests.
  :func:`set_credential` replaces only its owner's row for this address and, given ``live_hosts``, forgets
  the rows of addresses no live manifest names any more (a site a sealed update moved away
  from), so a name never gathers secrets nobody reads. Rejected: a fresh ref name for the moved
  feed (the person, or Add, would rewrite a draft to sign it in, and every move leaves a dead
  name), replacing the one row before Seal (the sealed revision goes dark), and holding the
  new secret beside the draft until Seal (a second credential store).
"""

from __future__ import annotations

import base64
import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, UTC
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Iterator

from .feed import address_parts, feed_address
from .wire_value import bounded_string, format_utc, opaque_id

__layer__ = "stores"

_FILE_VERSION = 3
#: The longest secret accepted (a bearer token or a password).
MAXIMUM_SECRET_BYTES = 8192


class CredentialScheme(str, Enum):
    BEARER = "bearer"
    BASIC = "basic"


class CredentialRefusal(str, Enum):
    """Why a read gets no credential. The values are ``ReadReason`` values (``sources``)."""

    MISSING = "credential_missing"
    HOST_MISMATCH = "credential_host_mismatch"


#: The host of a feed whose kind sends nowhere: equal to no saved address, so it holds no credential.
NO_ADDRESS = ""


def credential_host(url: str) -> str:
    """``scheme://name:port`` of an http(s) address — what a credential is saved for. The port is
    always written, so ``https://a`` and ``https://a:443`` are one address and ``:8443`` another."""

    scheme, name, port = address_parts(url)
    return f"{scheme}://{name}:{port}" if name else NO_ADDRESS


def feed_host(feed: dict[str, Any]) -> str:
    """The address ``feed``'s credential must be saved for (:data:`NO_ADDRESS` when it sends nowhere)."""

    address = feed_address(feed)
    return NO_ADDRESS if address is None else credential_host(address)


class SignInRevision(str, Enum):
    """Which of a monitor's two manifests a sign-in is for (``credential.set``'s ``revision``)."""

    SEALED = "sealed"
    DRAFT = "draft"


def revision_manifest(monitor: dict[str, Any], revision: SignInRevision) -> dict[str, Any]:
    """The manifest of ``monitor`` (a ``LensStore`` summary) a sign-in for ``revision`` reads its
    address off. Refused ``monitor_retired``, and ``not_sealed`` / ``no_draft`` when it holds none."""

    from .store_values import LensStoreError, MonitorState, StoreRefusal

    held = {SignInRevision.SEALED: ((monitor["sealed"] or {}).get("manifest"), StoreRefusal.NOT_SEALED),
            SignInRevision.DRAFT: (monitor["draft"], StoreRefusal.NO_DRAFT)}
    manifest, absent = held[revision]
    if monitor["state"] == MonitorState.RETIRED.value:
        raise LensStoreError(StoreRefusal.RETIRED)
    if manifest is None:
        raise LensStoreError(absent)
    return manifest


def named_hosts(ref: str, manifests: Iterable[dict[str, Any]]) -> set[str]:
    """Every address the feeds naming ``ref`` in ``manifests`` read."""

    return {feed_host(feed) for manifest in manifests for feed in manifest["feeds"]
            if feed.get("credential_ref") == ref} - {NO_ADDRESS}


def sign_in_host(ref: str, manifests: Iterable[dict[str, Any]]) -> str:
    """The one address the feeds naming ``ref`` in ``manifests`` read — what a sign-in is saved for.

    Refused ``credential_host_unknown`` when no feed names the ref and
    ``credential_host_ambiguous`` when they read several addresses: a secret is never saved for
    an address nobody chose, and never for a guess between two."""

    from .store_values import LensStoreError, StoreRefusal

    hosts = named_hosts(ref, manifests)
    if len(hosts) != 1:
        raise LensStoreError(StoreRefusal.CREDENTIAL_HOST_AMBIGUOUS if hosts else StoreRefusal.CREDENTIAL_HOST_UNKNOWN)
    return hosts.pop()


@dataclass(frozen=True, slots=True)
class LensCredential:
    ref: str
    scheme: CredentialScheme
    secret: str = field(repr=False)
    username: str | None = None

    def headers(self) -> dict[str, str]:
        if self.scheme is CredentialScheme.BEARER:
            return {"Authorization": f"Bearer {self.secret}"}
        pair = f"{self.username or ''}:{self.secret}".encode()
        return {"Authorization": "Basic " + base64.b64encode(pair).decode("ascii")}

    def secret_forms(self) -> tuple[str, ...]:
        """Every spelling of the secret a redaction check must look for."""

        forms = [self.secret, base64.b64encode(self.secret.encode()).decode("ascii")]
        if self.scheme is CredentialScheme.BASIC:
            forms.append(self.headers()["Authorization"].split(" ", 1)[1])
        return tuple(forms)


def _home() -> Path:
    """The home whose ``lens/`` holds the credentials file: the one Lens root's parent."""

    from .store_values import lens_root

    return lens_root().parent.resolve()


def credentials_path() -> Path:
    """``<head home>/lens/credentials.json`` — resolved at call time."""

    return _home() / "lens" / "credentials.json"


_SignIns = dict[str, list[dict[str, Any]]]


def _valid_sign_ins(value: Any) -> bool:
    return isinstance(value, dict) and all(
        isinstance(rows, list) and all(isinstance(row, dict) for row in rows) for rows in value.values()
    )


def _read_credentials_file(*, writing: bool = False) -> dict[str, Any]:
    """A write must never replace an unreadable shared file with one account's sign-ins."""

    from .store_values import LensStoreError, StoreRefusal

    try:
        document = json.loads(credentials_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        document = None
    if isinstance(document, dict) and _valid_sign_ins(document.get("credentials")):
        accounts = document.get("accounts", {})
        if isinstance(accounts, dict) and all(_valid_sign_ins(value) for value in accounts.values()):
            return document
    if writing:
        raise LensStoreError(StoreRefusal.CREDENTIAL_STORE_UNREADABLE)
    return {}


def _sign_ins(document: dict[str, Any], owner: str | None) -> _SignIns:
    """Only unattributed monitors use the unscoped namespace. No fallback across owners."""

    unscoped = document.setdefault("credentials", {})
    return unscoped if owner is None else document.setdefault("accounts", {}).setdefault(owner, {})


@contextmanager
def _edit_sign_ins(owner: str | None) -> Iterator[_SignIns]:
    """Expose one namespace under the file lock and atomically publish the whole document."""

    from agent_runtime.store import store_lock
    from agent_runtime.vocabulary import HarnessLockUnavailable
    from utils import atomic_json_write
    from .store_values import LensStoreError, StoreRefusal

    path = credentials_path()
    try:
        # Multiple serves can share a head home. Lock the stable sibling
        # across read and replace to preserve concurrent owners' updates.
        with store_lock(path.with_suffix(".lock")):
            document = _read_credentials_file(writing=True)
            yield _sign_ins(document, owner)
            document["version"] = _FILE_VERSION
            atomic_json_write(path, document, indent=2, sort_keys=True, mode=0o600)
    except (HarnessLockUnavailable, OSError):
        raise LensStoreError(StoreRefusal.CREDENTIAL_STORE_UNREADABLE) from None


def set_credential(ref: str, *, owner: str | None, scheme: str, secret: str, host: str | None,
                   username: str | None = None, now: datetime | None = None,
                   live_hosts: Iterable[str] | None = None) -> dict[str, Any]:
    """Write (or rotate) ``ref``'s sign-in for ``host`` in this home's file (:func:`credential_host`;
    None for an ingress route's secret, which is sent nowhere). The name's rows for other addresses
    stay, except — given ``live_hosts``, the addresses live manifests name it at — the ones for an
    address outside them, which nothing reads any more. Returns its status, never the value."""

    ref = opaque_id(ref)
    kind = CredentialScheme(scheme)
    secret = bounded_string(secret, maximum=MAXIMUM_SECRET_BYTES)
    if kind is CredentialScheme.BASIC:
        username = bounded_string(username or "", maximum=256, empty=True)
    else:
        username = None
    row: dict[str, Any] = {"scheme": kind.value, "secret": secret,
                           "rotated_at": format_utc(now or datetime.now(UTC))}
    if username is not None:
        row["username"] = username
    if host is not None:
        row["host"] = host
    kept = None if live_hosts is None else set(live_hosts)
    with _edit_sign_ins(owner) as rows:
        # Never prune an ingress route's secret during an outbound sign-in.
        rows[ref] = [other for other in rows.get(ref, [])
                     if other.get("host") != host and (
                         other.get("host") is None or kept is None or other.get("host") in kept)] + [row]
    return {"ref": ref, "set": True, "rotated_at": row["rotated_at"], "host": host}


def forget_credential(ref: str, *, owner: str | None) -> bool:
    """Forget only the revoked route's inbound secret, retaining unrelated sign-ins."""

    ref = opaque_id(ref)
    with _edit_sign_ins(owner) as rows:
        held = rows.get(ref, [])
        kept = [row for row in held if row.get("host") is not None]
        if len(held) == len(kept):
            return False
        if kept:
            rows[ref] = kept
        else:
            del rows[ref]
    return True


def _saved_for(ref: str, owner: str | None, host: str | None
               ) -> tuple[dict[str, Any] | None, CredentialRefusal | None]:
    """``(row, refusal)``: this home's row for ``ref`` and why a caller at ``host`` may not use it
    (None when it may). The ONE place a saved address meets the address about to be used: the
    row saved for exactly ``host``, else the name's newest row with ``credential_host_mismatch``."""

    sign_ins = _sign_ins(_read_credentials_file(), owner)
    rows = [row for row in sign_ins.get(opaque_id(ref), []) if isinstance(row.get("secret"), str) and row["secret"]]
    for row in rows:
        if row.get("host") == host:
            return row, None
    return (rows[-1], CredentialRefusal.HOST_MISMATCH) if rows else (None, CredentialRefusal.MISSING)


def credential_status(ref: str, *, owner: str | None, host: str | None) -> dict[str, Any]:
    """``{ref, set, rotated_at, host}`` for a caller at ``host`` — presence and rotation only (the
    Launcher's write-only view). ``set`` is true only when the value would be sent to ``host``;
    ``host`` is the address it is saved for (null: none, or saved before addresses were recorded;
    when ``set`` is false and the name is saved elsewhere, the address of its newest sign-in)."""

    row, refusal = _saved_for(ref, owner, host)
    return {"ref": ref, "set": refusal is None, "rotated_at": None if row is None else row.get("rotated_at"),
            "host": None if row is None else row.get("host")}


def resolve_credential(ref: str, *, owner: str | None, host: str | None) -> LensCredential | CredentialRefusal:
    """The credential for one read at ``host`` (None: an ingress route's own secret), or why not."""

    row, refusal = _saved_for(ref, owner, host)
    if refusal is not None:
        return refusal
    try:
        scheme = CredentialScheme(row.get("scheme"))
    except ValueError:
        return CredentialRefusal.MISSING
    return LensCredential(ref=ref, scheme=scheme, secret=row["secret"], username=row.get("username"))
