"""Who may read or change a workspace: the account access rule.

Moved verbatim from ``project_files/agent_tree.py`` (row
``RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE``); the next commit merges
its two rules into one.
"""

from __future__ import annotations

__layer__ = "stores"

from dataclasses import dataclass


def project_permitted(workspace_id: str, reader, *, write: bool) -> bool:
    """Check current membership once per operation on an instance's workspace.

    Only an operator-provisioned realm sync credential with a matching
    client_scope can stand for the authenticated account. Without one, or
    for a local realm with an allow-all sync stub, only the operator qualifies.
    Pull grants read access. A context write additionally requires publish.
    """
    from agent_runtime.store import RealmStore, WorkspaceStore

    if reader.operator:
        return True
    if not reader.scope or not workspace_id:
        return False
    try:
        workspace = WorkspaceStore().get(workspace_id)
        if workspace.archived or not workspace.realm_id:
            return False
        realm = RealmStore().get(workspace.realm_id)
        return bool(realm.server_id and _in_realm(workspace, realm)
                    and _realm_access(realm, reader.scope, write=write))
    except Exception:
        return False


def _in_realm(workspace, realm):
    return (not realm.archived and workspace.realm_id == realm.id and workspace.id in realm.workspace_ids
            and workspace.id not in realm.deleted_workspace_ids)


def _realm_access(realm, scope, *, write):
    from agent_runtime.realms import load_realm_sync_credential, read_realm_revocation, select_membership_provider

    try:
        if read_realm_revocation(realm.id) is not None:
            return False
        if not realm.server_id:
            return True
        credential = load_realm_sync_credential(expected_scope=scope)
        provider = select_membership_provider(realm, credential)
        return provider.authorize(realm, "publish" if write else "pull").allowed
    except Exception:
        # Missing, expired, revoked, malformed or unreachable authority.
        return False


@dataclass(frozen=True, slots=True)
class AccountWorkspace:
    """The local identity reviewed by the live workspace membership check."""

    id: str
    name: str
    archived: bool
    created_at: object
    realm_id: str | None
    server_id: str | None

    def current(self, *, write):
        """Check local adoption and revocation under the writer without a network request."""
        from agent_runtime.store import WorkspaceStore, RealmStore
        from agent_runtime.realms import read_realm_revocation

        try:
            live = WorkspaceStore().get(self.id)
            if live.id != self.id or live.created_at != self.created_at or live.realm_id != self.realm_id:
                return False
            if write and live.archived:
                return False
            if self.realm_id is None:
                return True
            realm = RealmStore().get(self.realm_id)
            return (realm.server_id == self.server_id and _in_realm(live, realm)
                    and read_realm_revocation(realm.id) is None)
        except Exception:
            return False


def account_workspaces(scope, *, write=False, workspace_id=None):
    """Workspaces readable by a checked console. Archived rows still need authorization.

    Local workspaces carry no server grant. Server workspaces share the project
    membership decision, once per realm for the duration of this operation.
    """
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.vocabulary import NotFound

    if workspace_id is None:
        candidates = WorkspaceStore().list_all(include_archived=True)
        realms = {r.id: r for r in RealmStore().list_all()}
    else:
        try:
            workspace = WorkspaceStore().get(workspace_id)
            candidates = [workspace]
            realms = {workspace.realm_id: RealmStore().get(workspace.realm_id)} if workspace.realm_id else {}
        except (FileNotFoundError, KeyError, NotFound):
            return {}
    allowed = {}
    grants = {}
    for workspace in candidates:
        realm = realms.get(workspace.realm_id)
        if workspace.realm_id and scope is not None:
            if realm is None or not _in_realm(workspace, realm):
                continue
            grant = (realm.id, write and not workspace.archived)
            if grant not in grants:
                grants[grant] = _realm_access(realm, scope, write=grant[1])
            if not grants[grant]:
                continue
        allowed[workspace.id] = AccountWorkspace(
            workspace.id, workspace.name, workspace.archived, workspace.created_at,
            workspace.realm_id, realm.server_id if realm is not None else None)
    return allowed
