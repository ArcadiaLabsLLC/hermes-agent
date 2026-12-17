"""Stage 43 — backend-authoritative realm sync membership + credential intake.

Fills the ``RealmMembershipProvider`` seam in ``realm_sync.py`` with the
Eternia backend permission route. Server-bound realms authorize every sync
action against ``GET {api_base}/realms/{realm_id}/sync/permission`` using a
launcher-brokered short-TTL credential; any transport, contract, or
credential failure FAILS CLOSED. Server-less realms (``server_id is None``)
keep the local allow stub and are byte-identical to pre-Stage-43 behavior.

Credential material (api_token / git_authorization) must never appear in
envelopes, events, safe_details, or logs, and never on a command line (any
program on the computer can read those) — only expiry metadata is safe.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone, UTC
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from hermes_time import now

from agent_runtime.vocabulary import NotFound
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event, Realm
from agent_runtime.realms.sync.realm_sync.models import MembershipDecision, RealmMembershipProvider, RealmSyncError
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.realms.rekey.realm_rekey_journal import RekeyOwner, bind_rekey_owner, clear_rekey_owner, confirm_adoption

__layer__ = "stores"

CREDENTIAL_ENV_VAR = "HERMES_REALM_SYNC_CREDENTIAL"
CREDENTIAL_SCHEMA_VERSION = 1
SYNC_ACTIONS = frozenset({"pull", "publish", "status"})
_REQUIRED_TEXT_FIELDS = ("realm_id", "api_base", "api_token", "git_url", "git_authorization")
_DENY_CODES = {"membership_denied", "role_insufficient", "sync_auth_failed", "invalid_request"}
_HTTP_TIMEOUT_SECONDS = 10.0


def _user_agent() -> str:
    """Explicit UA for every realm-sync backend request. The stdlib
    default (``Python-urllib/3.x``) is bot-blocked by the Cloudflare
    edge in front of the production API — those requests die as bare
    403s that used to masquerade as ``membership_denied``."""
    try:
        from hermes_cli import __version__ as version
    except Exception:  # UA must never break a sync call
        version = "unknown"
    return f"Hermes-Agent/{version} (realm-sync)"


class CredentialSubject(str, Enum):
    """What the frozen credential's ``realm_id`` names (backend 02 §5, §4c;
    education git-course lane Stage 5). The key was never renamed — a subject
    ref rides in it: ``course:<id>`` is an education git course's clone
    credential and never authorizes a realm; ``local:<hermes realm id>`` is a
    LOCAL (server-less) realm's credential from ``POST /api/me/realms/local:<id>/
    sync/credential`` — the personal repo's git authorization, no backend realm
    row; ``publishing:<server realm id>`` is a realm's PUBLISHING repository
    (backend ``POST /api/realms/{id}/publishing-host/credential``,
    REALM-PUBLISHING-CREDENTIAL) and never authorizes the realm's sync — only
    ``agent_runtime.realms.publishing.realm_publishing`` takes it."""

    SERVER_REALM = "realm"
    LOCAL_REALM = "local"
    COURSE = "course"
    PUBLISHING = "publishing"


#: ``realm_id`` prefix -> the subject it names; no prefix is a server realm id.
_SUBJECT_PREFIXES: dict[str, CredentialSubject] = {
    "local:": CredentialSubject.LOCAL_REALM,
    "course:": CredentialSubject.COURSE,
    "publishing:": CredentialSubject.PUBLISHING,
}


@dataclass(frozen=True, slots=True)
class RealmSyncCredential:
    """Parsed launcher-brokered sync credential (contract frozen, schema v1)."""

    schema_version: int
    realm_id: str
    api_base: str
    api_token: str
    git_url: str
    git_authorization: str
    expires_at: datetime
    #: The publishing member's Eternia public id (a UUID), when the backend sends it: the ONLY
    #: member identity a realm-sync commit carries, as its ``Eternia-Member`` trailer (owner RULED
    #: 2026-11-14, RT-REALM-SYNC-COMMITS-NAME-NOBODY). Optional and additive to the frozen v1
    #: shape; anything that is not a UUID is dropped, never written into a commit.
    member_public_id: str = ""

    @classmethod
    def parse(cls, raw: Any) -> RealmSyncCredential:
        if not isinstance(raw, dict):
            raise RealmSyncError("sync_auth_failed", "Realm sync credential must be a JSON object.")
        if raw.get("schema_version") != CREDENTIAL_SCHEMA_VERSION:
            raise RealmSyncError("sync_auth_failed", "Realm sync credential has an unsupported schema_version.")
        values: dict[str, str] = {}
        for field_name in _REQUIRED_TEXT_FIELDS:
            text = str(raw.get(field_name) or "").strip()
            if not text:
                raise RealmSyncError("sync_auth_failed", f"Realm sync credential is missing required field: {field_name}.")
            values[field_name] = text
        expires_at = _parse_expiry(raw.get("expires_at"))
        credential = cls(schema_version=CREDENTIAL_SCHEMA_VERSION, expires_at=expires_at,
                         member_public_id=_member_public_id(raw.get("member_public_id")), **values)
        if credential.is_expired():
            raise RealmSyncError(
                "sync_auth_failed",
                "Realm sync credential is expired; request a fresh credential from the launcher.",
                safe_details={"expires_at": expires_at.isoformat()},
            )
        return credential

    @classmethod
    def load(cls, path: Path | str, *, expected_scope: str | None = None) -> RealmSyncCredential:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            raise RealmSyncError("sync_auth_failed", "Realm sync credential file could not be read.") from exc
        try:
            raw = json.loads(text)
        except ValueError as exc:
            raise RealmSyncError("sync_auth_failed", "Realm sync credential file is not valid JSON.") from exc
        # Only the operator-configured credential file can attest its account.
        # A device's inline credential, URL or claimed member id grants no file access.
        if expected_scope is not None and (not isinstance(raw, dict) or raw.get("client_scope") != expected_scope):
            raise RealmSyncError("sync_auth_failed", "No credential bound to this account.")
        return cls.parse(raw)

    def is_expired(self) -> bool:
        return now().astimezone(UTC) >= self.expires_at

    @property
    def subject(self) -> CredentialSubject:
        for prefix, subject in _SUBJECT_PREFIXES.items():
            if self.realm_id.startswith(prefix):
                return subject
        return CredentialSubject.SERVER_REALM

    @property
    def subject_id(self) -> str:
        """``realm_id`` without its subject prefix."""
        for prefix in _SUBJECT_PREFIXES:
            if self.realm_id.startswith(prefix):
                return self.realm_id[len(prefix):]
        return self.realm_id

    def admits_realm(self, realm: Realm) -> bool:
        """Whether this credential was minted for ``realm``: a server realm by its
        id, a server-less realm by ``local:<id>`` (or its bare id, the pre-§4c
        shape). A course credential admits no realm."""
        if self.subject is CredentialSubject.LOCAL_REALM:
            return not realm.server_id and self.subject_id == realm.id
        return self.subject is CredentialSubject.SERVER_REALM and self.subject_id == realm.id

    @property
    def has_backend_realm(self) -> bool:
        """Whether the backend holds a realm row for this subject, so the
        ``/realms/{id}/…`` routes (publish notify) exist. A local realm has none."""
        return self.subject is CredentialSubject.SERVER_REALM

    def git_extra_config(self) -> list[str]:
        """Per-invocation git config — never written to .git/config, never logged, never on a command line
        (``vocabulary.git_cmd.run_git`` puts it in git's environment). For ``git_url``'s own address only; empty
        for a remote that is not reached over http(s), which no header signs in to."""
        try:
            parts = urllib.parse.urlsplit(self.git_url)
        except ValueError:
            return []
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return []
        address = f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}"
        return [f"http.{address}/.extraHeader=Authorization: {self.git_authorization}"]

    def bearer_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_token}", "Accept": "application/json"}


def _member_public_id(raw: Any) -> str:
    """The canonical UUID text of ``raw``, or ``""`` -- a commit trailer never carries anything else."""
    try:
        return str(uuid.UUID(str(raw or "").strip()))
    except ValueError:
        return ""


def load_realm_sync_credential(credential_file: str | None = None, *, expected_scope: str | None = None) -> RealmSyncCredential | None:
    """Resolve a credential from an explicit path or the env fallback.

    Explicit ``--credential-file`` wins over ``HERMES_REALM_SYNC_CREDENTIAL``.
    Returns ``None`` when neither is set; a set-but-invalid credential raises
    ``sync_auth_failed`` (fail closed — never silently degrade to the stub).
    """
    path = str(credential_file or "").strip() or os.environ.get(CREDENTIAL_ENV_VAR, "").strip()
    if not path:
        return None
    return RealmSyncCredential.load(path, expected_scope=expected_scope)


def require_credential_admits(realm: Realm, credential: RealmSyncCredential | None) -> None:
    """Refuse a credential minted for another subject (a course, another realm),
    server-less realm or not: its git authorization and api token are not this
    realm's. ``None`` passes — whether a credential is REQUIRED is the
    provider selection's question."""
    if credential is not None and not credential.admits_realm(realm):
        raise RealmSyncError(
            "sync_auth_failed",
            "Realm sync credential was issued for a different subject.",
            safe_details={"credential_subject": credential.subject.value},
        )


def select_membership_provider(realm: Realm, credential: RealmSyncCredential | None) -> RealmMembershipProvider:
    """Stage 43 provider selection (Decision 4 / spec C1).

    - ``server_id is None``  → local allow stub (pre-Stage-43 behavior, unchanged).
    - server-bound + credential → backend-authoritative provider.
    - server-bound + no credential → fail closed (never the allow stub).
    - a credential minted for another subject (a course, another realm) →
      fail closed, server-less or not: its git authorization is not this
      realm's.
    """
    require_credential_admits(realm, credential)
    if not realm.server_id:
        return RealmMembershipProvider()
    if credential is None:
        raise RealmSyncError(
            "sync_auth_failed",
            "Server-bound realms require a launcher-brokered sync credential; pass --credential-file or set HERMES_REALM_SYNC_CREDENTIAL.",
        )
    return BackendRealmMembershipProvider(credential)


class BackendRealmMembershipProvider(RealmMembershipProvider):
    """Backend-authoritative sync authorization via the Stage 43 permission route."""

    def __init__(self, credential: RealmSyncCredential):
        self._credential = credential

    def authorize(self, realm: Realm, action: str) -> MembershipDecision:
        if action not in SYNC_ACTIONS:
            return MembershipDecision(False, "invalid_request", f"unsupported sync action: {action}")
        credential = self._credential
        if credential.realm_id != realm.id:
            return MembershipDecision(False, "sync_auth_failed", "Realm sync credential was issued for a different realm.")
        if credential.is_expired():
            return MembershipDecision(False, "sync_auth_failed", "Realm sync credential is expired; request a fresh credential from the launcher.")
        return ask_backend_permission(credential, realm.id, action)


def ask_backend_permission(credential: RealmSyncCredential, backend_realm_id: str, action: str) -> MembershipDecision:
    """The backend's answer to "may this credential's member ``action`` the realm ``backend_realm_id``"
    (``GET /realms/{id}/sync/permission``, ``sync_permission`` — the ONE authority), fail closed.

    The caller has already matched the credential to the realm: ``BackendRealmMembershipProvider`` for a
    sync credential, ``agent_runtime.realms.publishing.realm_publishing`` for a ``publishing:`` one (whose api token is the
    same realm's)."""
    url = (
        f"{credential.api_base.rstrip('/')}/realms/{urllib.parse.quote(backend_realm_id, safe='')}"
        f"/sync/permission?action={urllib.parse.quote(action, safe='')}"
    )
    try:
        status, payload = _request_json("GET", url, headers=credential.bearer_headers())
    except RealmSyncError:
        return MembershipDecision(
            False,
            "sync_remote_unreachable",
            f"Realm sync authorization backend is unreachable; denying {action} (fail closed).",
        )
    return _decision_from_response(status, payload, action=action)


def adopt_realms(
    credential: RealmSyncCredential, *, server_id: str | None = None, dry_run: bool = False,
    make_way: Callable[[list[str]], Any] | None = None,
    owner: RekeyOwner | None = None,
) -> list[Realm]:
    """Fetch granted realms from the backend and upsert local Realm records.

    Idempotent: an unchanged realm is not rewritten; existing ``workspace_ids``
    are always preserved on re-adopt. ``sync_manifest_ref`` is set from the
    backend-provided ``git_url`` so ``_ensure_sync_repo`` clones the brokered
    remote on first sync.

    ``make_way`` is called once with the granted realm ids before anything is
    upserted (never on a dry run): the re-join's hook, which moves a local copy
    still holding one of those ids aside (``realm_rekey_triggers``) or raises its
    refusal. A realm a member left is therefore adopted FRESH, as a first-time
    joiner's — never bound again by its id.
    """
    granted_at = now()
    url = f"{credential.api_base.rstrip('/')}/realms"
    status, payload = _request_json("GET", url, headers=credential.bearer_headers())
    if status in {401, 403}:
        decision = _decision_from_response(status, payload, action="adopt")
        raise RealmSyncError(decision.code or "membership_denied", decision.message or "Realm adopt was denied by the backend.")
    if status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise RealmSyncError(
            "sync_remote_unreachable",
            "Realm adopt received an unexpected backend response.",
            retryable=True,
            safe_details={"status": status},
        )
    store = RealmStore()
    adopted: list[Realm] = []
    granted = []
    for item in payload["items"]:
        if not isinstance(item, dict):
            continue
        realm_id = str(item.get("id") or "").strip()
        item_server_id = str(item.get("server_id") or "").strip() or None
        if not realm_id or not item_server_id:
            continue
        if server_id and item_server_id != server_id:
            continue
        granted.append((item, realm_id, item_server_id))
    if make_way is not None and not dry_run:
        make_way([realm_id for _, realm_id, _ in granted])
    for item, realm_id, item_server_id in granted:
        git_url = str(item.get("git_url") or "").strip()
        if not git_url and realm_id == credential.realm_id:
            git_url = credential.git_url
        adopted.append(
            _upsert_realm(
                store,
                realm_id=realm_id,
                server_id=item_server_id,
                name=str(item.get("name") or "").strip() or realm_id,
                slug=str(item.get("slug") or "").strip(),
                git_url=git_url,
                default_workspace_id=str(item.get("default_workspace_id") or "").strip() or None,
                default_workspace_name=str(item.get("default_workspace_name") or "Default").strip() or "Default",
                default_workspace_version=_nonnegative_int(item.get("default_workspace_version")),
                dry_run=dry_run, owner=owner, granted_at=granted_at,
            )
        )
    if not dry_run:
        from agent_runtime.realms.sync.realm_sync.revocation import clear_realm_revocation

        for realm in adopted:
            _append_realm_adopted_event(realm)
            clear_realm_revocation(realm)  # a re-grant lifts a realm.revoked mark (a git-host loss)
    return adopted


def _append_realm_adopted_event(realm: Realm) -> None:
    """Advance the EventLog watermark so stream/read-model consumers see
    the store mutation (event-less writes are invisible to them). Best
    effort: a broken event log must never fail the adopt itself."""
    try:
        EventLog().append(
            Event(
                now(),
                "realm.adopted",
                None,
                None,
                None,
                {
                    "realm_id": realm.id,
                    "name": realm.name,
                    "server_id": realm.server_id,
                    "default_workspace_id": realm.default_workspace_id,
                    "default_workspace_version": realm.default_workspace_version,
                },
            )
        )
    except Exception:  # evidence channel, not the mutation
        pass


def notify_realm_published(credential: RealmSyncCredential, realm_id: str, *, commit: str, artifact_counts: dict[str, int]) -> None:
    """POST the counts-only publish notification (spec C4). Raises on any failure;
    the caller downgrades that to a ``warnings[]`` entry — never a publish failure."""
    url = f"{credential.api_base.rstrip('/')}/realms/{urllib.parse.quote(realm_id, safe='')}/sync/published"
    body = {"commit": str(commit), "artifact_counts": {str(kind): int(count) for kind, count in (artifact_counts or {}).items()}}
    status, _payload = _request_json("POST", url, headers=credential.bearer_headers(), body=body)
    if status not in {200, 204}:
        raise RealmSyncError(
            "sync_remote_unreachable",
            "Realm publish notification was rejected by the backend.",
            retryable=True,
            safe_details={"status": status},
        )


def report_git_auth_rejected(credential: RealmSyncCredential, realm: Realm) -> tuple[int, Any]:
    """POST that the git host refused this credential's authorization (backend ``603184bc``,
    RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH). Returns ``(status, body)`` for the caller to read:
    204 alive (re-broker), 409 ``realms.git_host_binding_lost`` / ``realms.git_host_unbound``.
    A server realm reports on ``/realms/{id}``; a local realm's credential on ``/me/realms/local:{id}``,
    the ref its credential was minted for. Raises ``sync_remote_unreachable`` on a transport failure."""
    base = credential.api_base.rstrip("/")
    if credential.has_backend_realm:
        url = f"{base}/realms/{urllib.parse.quote(realm.id, safe='')}/sync/auth-rejected"
    else:
        url = f"{base}/me/realms/{urllib.parse.quote(credential.realm_id, safe=':')}/sync/auth-rejected"
    return _request_json("POST", url, headers=credential.bearer_headers())


def _nonnegative_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _upsert_realm(
    store: RealmStore,
    *,
    realm_id: str,
    server_id: str,
    name: str,
    slug: str,
    git_url: str,
    default_workspace_id: str | None,
    default_workspace_name: str,
    default_workspace_version: int,
    dry_run: bool,
    granted_at: datetime,
    owner: RekeyOwner | None = None,
) -> Realm:
    workspace_store = WorkspaceStore()
    existing_default = None
    if default_workspace_id:
        try:
            existing_default = workspace_store.get(default_workspace_id)
        except NotFound:
            pass
        if existing_default is not None and existing_default.realm_id not in {None, realm_id}:
            raise RealmSyncError(
                "sync_conflict",
                "Realm default workspace identity is already owned by another realm; refusing to move it.",
                safe_details={"workspace_id": default_workspace_id, "realm_id": realm_id},
            )
    try:
        item = store.get(realm_id)
    except NotFound:
        item = None
    if item is None:
        if dry_run:
            ts = now()
            return Realm(
                id=realm_id,
                slug=slug or realm_id,
                name=name,
                created_at=ts,
                updated_at=ts,
                server_id=server_id,
                default_workspace_id=default_workspace_id,
                default_workspace_name=default_workspace_name,
                default_workspace_version=default_workspace_version,
                workspace_ids=[default_workspace_id] if default_workspace_id else [],
                sync_manifest_ref=git_url or None,
            )
        clear_rekey_owner(realm_id)
        item = store.create(
            name=name,
            server_id=server_id,
            realm_id=realm_id,
            default_workspace_id=default_workspace_id,
            default_workspace_name=default_workspace_name,
            default_workspace_version=default_workspace_version,
        )
        # A refresh, re-grant or another device's repeat must never take over an existing binding.
        bind_rekey_owner(item, owner)
    elif not dry_run and item.server_id == server_id:
        confirm_adoption(item, owner, granted_at)
    changed = False
    if name and item.name != name:
        item.name = name
        changed = True
    if slug and item.slug != slug:
        item.slug = slug
        changed = True
    if item.server_id != server_id:
        item.server_id = server_id
        changed = True
    if git_url and (item.sync_manifest_ref or "") != git_url:
        item.sync_manifest_ref = git_url
        changed = True
    if item.default_workspace_id != default_workspace_id:
        item.default_workspace_id = default_workspace_id
        changed = True
    if item.default_workspace_name != default_workspace_name:
        item.default_workspace_name = default_workspace_name
        changed = True
    if item.default_workspace_version != default_workspace_version:
        item.default_workspace_version = default_workspace_version
        changed = True
    if default_workspace_id and default_workspace_id not in item.workspace_ids:
        item.workspace_ids.append(default_workspace_id)
        changed = True
    if default_workspace_id and not dry_run:
        if existing_default is None:
            workspace_store.create(
                name=default_workspace_name,
                realm_id=realm_id,
                workspace_id=default_workspace_id,
            )
        elif existing_default.realm_id is None:
            existing_default.realm_id = realm_id
            workspace_store.save(existing_default)
    if changed and not dry_run:
        # emit_event=False: adopt_realms appends its own richer realm.adopted
        # event for this same mutation; a generic realm.updated would be a
        # duplicate watermark bump (Stage 12).
        item = store.save(item, emit_event=False)  # workspace_ids untouched — preserved on re-adopt
    return item


def _decision_from_response(status: int, payload: Any, *, action: str) -> MembershipDecision:
    body = payload if isinstance(payload, dict) else {}
    message = str(body.get("message") or "").strip()
    code = str(body.get("code") or "").strip()
    # Django Ninja HttpError bodies carry the deny code as {"detail": …}
    # (no code/message keys) — honor it so real backend reasons
    # (role_insufficient, …) survive instead of collapsing to the
    # generic membership_denied string.
    detail = str(body.get("detail") or "").strip()
    if detail:
        if not code and detail in _DENY_CODES:
            code = detail
        elif not message:
            message = detail
    if status == 200 and "allowed" in body:
        if body.get("allowed") is True:
            return MembershipDecision(True, code or None, message)
        return MembershipDecision(False, code if code in _DENY_CODES else "membership_denied", message or f"Realm membership does not allow {action}.")
    if status in {401, 403}:
        return MembershipDecision(
            False,
            code if code in _DENY_CODES else "membership_denied",
            message or f"Realm sync {action} was denied by the backend.",
        )
    # Anything else is a contract/transport failure — fail closed.
    return MembershipDecision(
        False,
        "sync_remote_unreachable",
        f"Realm sync authorization returned an unexpected response; denying {action} (fail closed).",
    )


def _parse_expiry(raw: Any) -> datetime:
    text = str(raw or "").strip()
    if not text:
        raise RealmSyncError("sync_auth_failed", "Realm sync credential is missing required field: expires_at.")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise RealmSyncError("sync_auth_failed", "Realm sync credential has an invalid expires_at timestamp.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = _HTTP_TIMEOUT_SECONDS,
) -> tuple[int, Any]:
    """Minimal stdlib JSON transport (no new dependencies). Returns (status, parsed_body).

    HTTP error statuses are returned for decision mapping; transport-level
    failures raise ``sync_remote_unreachable`` so every caller fails closed.
    """
    data = None
    request_headers = dict(headers or {})
    request_headers.setdefault("User-Agent", _user_agent())
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # api_base comes from the brokered credential
            return int(getattr(response, "status", 0) or 0), _parse_json_bytes(response.read())
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except OSError:
            raw = b""
        return int(exc.code), _parse_json_bytes(raw)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise RealmSyncError("sync_remote_unreachable", "Realm sync backend request failed.", retryable=True) from exc


def _parse_json_bytes(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
