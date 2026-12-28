"""Drive the real scoped review sequence in Realms integration tests."""
from datetime import datetime, timezone

from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
import agent_runtime.rpc_methods  # noqa: F401 — registers the verbs, as a serve does (a fresh interpreter has none)
from agent_runtime.serve_methods import serve_rpc


def call(name, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "review", "method": "runtime.realm." + name,
                                     "params": params})


def reviewed(method, params, request=call):
    if not method.startswith("runtime.realm."):
        return params
    name = method.removeprefix("runtime.realm.")
    if name not in {"get", "adopt", "revoked", "sync.status", "sync.changes", "sync.pull", "sync.publish", "agents.show",
                    "skills.list", "skills.share", "skills.sync", "skills.settle", "skills.put_back", "sync.history"}:
        return params
    identity = ensure_install_identity(roots.store_root()).install_id
    p = dict(params, install_id=identity)
    if name == "get":
        return p
    if name == "adopt":
        return dict(p, server_id="srv_team", dry_run=False)
    if name == "revoked":
        p.setdefault("occurred_at", datetime.now(timezone.utc).isoformat())
        return p
    detail = request("get", install_id=identity, realm_id=p["realm_id"])
    p.update(workspace_id=None, expected_binding=detail.get("result", {}).get("binding", {}).get("binding_revision", "missing"))
    if name in {"sync.publish", "sync.pull"}:
        status = request("sync.status", **{k: v for k, v in p.items() if k not in {"dry_run", "yes"}})
        p.update(dry_run=False, expected_sync_revision=status.get("result", {}).get("sync_revision", "unavailable"))
    if name == "skills.share":
        preview = request(name, **p, dry_run=True)
        p.update(dry_run=False, expected_share_revision=preview.get("result", {}).get("share_revision", "unavailable"))
    if name in {"skills.sync", "skills.settle"}:
        preview = request(name, **{k: v for k, v in p.items() if k != "choice"}, dry_run=True)
        p.update(dry_run=False, expected_link_revision=preview.get("result", {}).get("link_revision", "unavailable"))
    if name == "skills.put_back":
        preview = request(name, **p, dry_run=True)
        p.update(dry_run=False, expected_kept_revision=preview.get("result", {}).get("kept_revision", "unavailable"))
    return p


def settle_record(realm_id, *, key, take):
    from agent_runtime.realms import local_review
    workspace = key.split(":")[-1] if key.startswith("record::workspace:") else None
    current = local_review("held", realm_id, workspace_id=workspace)
    row = next(r for r in current["items"] if r["key"] == key)
    return local_review("sync.resolve", realm_id, key=key, take=take, workspace_id=workspace,
                        expected_hold_revision=row["hold_revision"], family="record", dry_run=False, yes=True)
