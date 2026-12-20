"""Authenticated route assertions shared by Realms operations. A workspace never narrows a transfer."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from agent_runtime.install_roots import read_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.vocabulary import NotFound, Realm, read_json
from agent_runtime.realms.locations import realm_binding_path
from agent_runtime.realm_kit import compare, seal
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_kit import read_realm_shared_from, read_realm_revocation

__layer__ = "lanes"


def invalid(field):
    raise RealmSyncError("invalid_request", f"Invalid or missing {field}.", safe_details={"field": field})


def text(params, key):
    value = params.get(key)
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        invalid(key)
    return value


def install():
    return read_install_identity(roots.store_root()).install_id


def check_install(params):
    actual = install()
    if not actual or actual != text(params, "install_id"):
        raise RealmSyncError("installation_changed", "Installation changed.")
    return actual


def binding(realm, installation):
    source = read_realm_shared_from(realm.id) if not realm.server_id else None
    kind = "server" if realm.server_id else ("local_copy" if source else "local")
    try:
        generation = adoption_stamp(realm)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise RealmSyncError("realm_busy", "Cannot verify the current adoption.") from exc
    revision = seal("binding", installation, realm.id, realm.server_id, generation,
                    realm.sync_manifest_ref, source, read_realm_revocation(realm.id))
    return {"server_id": realm.server_id, "binding_revision": revision, "realm_kind": kind, "label": realm.name}


def adoption_stamp(realm: Realm):
    """A team record's timestamp is replicated. The grant's incarnation is local."""
    if not realm.server_id:
        return None, realm.created_at
    path = realm_binding_path(realm.id)
    if not path.exists():
        # Directly created server realms have no broker adoption.
        return None, realm.created_at
    record = read_json(path)
    if record["realm_id"] != realm.id or record["server_id"] != realm.server_id:
        raise ValueError("Inconsistent realm binding")
    return record["generation"], datetime.fromisoformat(record["bound_at"])


@dataclass(frozen=True)
class Scope:
    realm: object
    scope: dict
    binding: dict
    principal: tuple

    @property
    def key(self):
        return self.scope, self.binding["binding_revision"], self.principal

    def result(self, effect="realm"):
        return {"scope": self.scope, "binding": self.binding, "effect": effect}


def checked_scope(params, caller):
    installation = check_install(params)
    realm_id = text(params, "realm_id")
    if roots.safe_path_token(realm_id) != realm_id:
        invalid("realm_id")
    realm = RealmStore().get(realm_id)
    if realm.id != realm_id:
        raise NotFound("Unknown realm")
    current = binding(realm, installation)
    compare(params.get("expected_binding"), current["binding_revision"])
    if realm.archived:
        raise RealmSyncError("target_mismatch", "This realm is archived.")
    if "workspace_id" not in params:
        invalid("workspace_id")
    workspace = params["workspace_id"]
    if workspace is not None:
        if roots.safe_path_token(text(params, "workspace_id")) != workspace:
            invalid("workspace_id")
        item = WorkspaceStore().get(workspace)
        if (item.id != workspace or item.realm_id != realm.id or item.archived
                or workspace in (realm.deleted_workspace_ids or ())
                or any(other.id != realm.id and workspace in (other.workspace_ids or ())
                       and workspace not in (other.deleted_workspace_ids or ())
                       for other in RealmStore().list_all(include_archived=True))):
            raise RealmSyncError("target_mismatch", "Workspace is not an active member of this realm.")
    identity = tuple(getattr(caller, name, None) for name in ("kind", "device_id", "machine_id", "peer_install_id"))
    return Scope(realm, {"install_id": installation, "realm_id": realm_id, "workspace_id": workspace}, current, identity)


def realm_detail(params):
    from agent_runtime.workspaces import read_realm
    from agent_runtime.store import realm_write_lock

    with realm_write_lock():
        installation = check_install(params)
        realm_id = text(params, "realm_id")
        row = read_realm(realm_id)
        if not row:
            raise NotFound("Unknown realm")
        return {"realm": row, "install_id": installation, "binding": binding(RealmStore().get(realm_id), installation)}
