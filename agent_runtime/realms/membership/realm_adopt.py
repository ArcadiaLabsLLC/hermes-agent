"""Adopting the realms the backend grants you: upserts each granted realm's record and default workspace, binds
its re-key owner and announces the adopt on the event log.

The verb half of realm membership; the backend ask and the credential it rides on are realm-kit's
(``realm_membership.fetch_realm_grants``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from hermes_time import now

from agent_runtime.vocabulary import NotFound
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event, Realm
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.realm_membership import RealmSyncCredential, fetch_realm_grants
from agent_runtime.realm_rekey import RekeyOwner, bind_rekey_owner, clear_rekey_owner, confirm_adoption

__layer__ = "stores"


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
    items = fetch_realm_grants(credential)
    store = RealmStore()
    adopted: list[Realm] = []
    granted = []
    for item in items:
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
        from agent_runtime.realm_kit import clear_realm_revocation
        from agent_runtime.work import let_in_again

        readable, _ = WorkspaceStore().scan_all()
        for realm in adopted:
            _append_realm_adopted_event(realm)
            for workspace_id in {*realm.workspace_ids, *(item.id for item in readable if item.realm_id == realm.id)}:
                let_in_again(workspace_id, granted_at=granted_at, server_id=realm.server_id)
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
