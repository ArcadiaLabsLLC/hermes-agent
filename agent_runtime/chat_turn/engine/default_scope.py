"""The install's default scope: the fixed-id ``realm_default`` realm and its ``ws_default`` workspace.

``ensure_default_scope`` makes either half when it is missing and parks the active
pointers on it. There is one way the default is made: an older local realm that
happens to be named Default is an ordinary realm the operator keeps or deletes
(RT-PKG-THE-DEFAULT-SCOPE-REPAIR-FOR-OLDER-DUPLICATE-SCOPES-IS-DELETED).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeVar

from agent_runtime.store import RealmStore, WorkspaceStore, lift_deleted_workspace
from agent_runtime.vocabulary import NotFound, Realm, StoreCorrupt, Workspace

__layer__ = "stores"


DEFAULT_REALM_ID = "realm_default"
DEFAULT_WORKSPACE_ID = "ws_default"
DEFAULT_SCOPE_NAME = "Default"

#: The basis a boot parks a pointer under: older than any intent an operator can
#: issue, so a ``use`` that reaches the store after the boot always wins the
#: activation compare-and-set, however long ago it was issued.
_BOOT_PARK_BASIS = "1970-01-01T00:00:00+00:00"


@dataclass(frozen=True, slots=True)
class DefaultScope:
    realm: Realm
    workspace: Workspace
    created_realm: bool
    created_workspace: bool


def ensure_default_scope(
    *, agent_ids: list[str] | None = None, boot: bool = False
) -> DefaultScope:
    """Make the install's default realm and workspace where missing, then park the pointers.

    Idempotent (``harness init`` and every serve boot run it): ids, roster edits,
    names and sibling workspaces are never overwritten. A ``realm_default`` bound to
    a server, or a ``ws_default`` that belongs to any other realm, is refused as
    ``StoreCorrupt`` before either half is written.

    ``harness init`` (``boot=False``) re-parks a missing or archived realm pointer on
    the default, and a workspace pointer that does not belong to the active default
    realm on ``ws_default``. ``boot=True`` is the serve-boot form: it parks only
    pointers that are empty (``_park_empty_pointers``), so a store a serve start made
    opens its realm's default workspace
    (RT-PKG-A-FRESH-INSTALL-OPENS-ITS-REALMS-DEFAULT-WORKSPACE-ITSELF) while a
    workspace an operator chose is never moved.
    """

    realm_store = RealmStore()
    workspace_store = WorkspaceStore()

    realm = _get_scoped(realm_store, DEFAULT_REALM_ID)
    workspace = _get_scoped(workspace_store, DEFAULT_WORKSPACE_ID)
    if realm is not None and realm.server_id:
        raise StoreCorrupt(f"{DEFAULT_REALM_ID} is reserved for the local default realm")
    if workspace is not None and workspace.realm_id != DEFAULT_REALM_ID:
        raise StoreCorrupt(f"{DEFAULT_WORKSPACE_ID} is reserved for the local default realm")

    created_realm = realm is None
    if realm is None:
        realm = realm_store.create(
            name=DEFAULT_SCOPE_NAME,
            realm_id=DEFAULT_REALM_ID,
            default_workspace_id=DEFAULT_WORKSPACE_ID,
            default_workspace_name=DEFAULT_SCOPE_NAME,
        )
    created_workspace = workspace is None
    if workspace is None:
        workspace = workspace_store.create(
            name=DEFAULT_SCOPE_NAME,
            workspace_id=DEFAULT_WORKSPACE_ID,
            realm_id=realm.id,
            agent_ids=agent_ids,
        )

    realm_changed = False
    if realm.default_workspace_id != workspace.id:
        realm.default_workspace_id = workspace.id
        realm_changed = True
    if realm.default_workspace_name != workspace.name:
        realm.default_workspace_name = workspace.name
        realm_changed = True
    if workspace.id not in realm.workspace_ids:
        realm.workspace_ids.append(workspace.id)
        realm_changed = True
    # A LIFT, not a bare local removal: the MARKER is what reaches the other
    # members (see ``store.lift_deleted_workspace``). Under RD-11's set-union
    # merge a removal is an absence, indistinguishable from "that peer never
    # heard about this delete", so the next pull from any member still carrying
    # the id put it straight back and the restore never left this machine.
    if lift_deleted_workspace(realm, workspace.id):
        realm_changed = True
    if realm_changed:
        realm = realm_store.save(realm)

    if boot:
        _park_empty_pointers(realm_store, workspace_store, realm=realm)
    else:
        _repark_stale_pointers(realm_store, workspace_store, realm=realm, workspace=workspace)
    return DefaultScope(
        realm=realm,
        workspace=workspace,
        created_realm=created_realm,
        created_workspace=created_workspace,
    )


def _repark_stale_pointers(
    realm_store: RealmStore,
    workspace_store: WorkspaceStore,
    *,
    realm: Realm,
    workspace: Workspace,
) -> None:
    """``harness init``'s park: re-running init after joining a realm must not pull
    the operator back to Default, so only a missing realm pointer, or a workspace
    pointer outside the active default realm, is re-parked."""

    active_realm_id = realm_store.active_id()
    if active_realm_id is None or _get_scoped(realm_store, active_realm_id) is None:
        realm_store.set_active(realm.id)
        active_realm_id = realm.id
    if active_realm_id != realm.id:
        return
    active_workspace_id = workspace_store.active_id()
    if active_workspace_id is None or not _workspace_belongs_to_realm(
        workspace_store, active_workspace_id, realm.id
    ):
        workspace_store.set_active(workspace.id)


def _park_empty_pointers(
    realm_store: RealmStore, workspace_store: WorkspaceStore, *, realm: Realm
) -> None:
    """A boot's park: fill the active pointers only where they are empty.

    A set workspace pointer is the operator's, wherever it points (even with
    no realm pointer), so nothing moves. Otherwise an empty realm pointer
    takes the default realm, and the active realm's default workspace takes the
    empty workspace pointer. Both writes go through ``set_active``, so the
    ``realm.activated`` / ``workspace.activated`` events (and with them the
    ``runtime.lists.changed`` notices) publish the park, under
    :data:`_BOOT_PARK_BASIS`; a pointer an operator cleared under a basis of
    their own refuses the park as ``superseded``.
    """

    if workspace_store.active_id() is not None:
        return
    active_realm_id = realm_store.active_id()
    if active_realm_id is None:
        realm_store.set_active(realm.id, issued_at=_BOOT_PARK_BASIS)
        active_realm_id = realm_store.active_id()
    active_realm = _get_scoped(realm_store, active_realm_id) if active_realm_id else None
    if active_realm is None or not active_realm.default_workspace_id:
        return
    if _workspace_belongs_to_realm(
        workspace_store, active_realm.default_workspace_id, active_realm.id
    ):
        workspace_store.set_active(
            active_realm.default_workspace_id, issued_at=_BOOT_PARK_BASIS
        )


_Scoped_co = TypeVar("_Scoped_co", Realm, Workspace, covariant=True)


class _ScopedStore(Protocol[_Scoped_co]):
    def get(self, item_id: str) -> _Scoped_co: ...


def _get_scoped(store: _ScopedStore[_Scoped_co], item_id: str) -> _Scoped_co | None:
    """The realm or workspace ``item_id`` names in ``store``, or None when it is
    missing or archived; typed per store (``Realm | None`` / ``Workspace | None``)."""
    try:
        item = store.get(item_id)
    except NotFound:
        return None
    return None if item.archived else item


def _workspace_belongs_to_realm(
    store: WorkspaceStore, workspace_id: str, realm_id: str
) -> bool:
    workspace = _get_scoped(store, workspace_id)
    return workspace is not None and workspace.realm_id == realm_id
