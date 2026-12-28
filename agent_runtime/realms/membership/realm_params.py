"""The keys each reviewed realm request honours and those it needs: the tables the request check and the serve manifest read.

A ``models`` module with no imports, so the serve's manifest tables (``serve_rpc/twin_params.py``,
``serve_rpc/registry.py``) read it through the realms door without loading the request lanes.
"""

from __future__ import annotations

__layer__ = "models"

_SCOPE = {"install_id", "realm_id", "expected_binding", "workspace_id"}
_SYNC = {"dry_run", "expected_sync_revision"}
#: request name -> the keys it accepts; any other key is refused ``invalid_request`` (``requests.realm_request``).
REALM_FIELDS: dict[str, frozenset[str]] = {name: frozenset(fields) for name, fields in {
    "get": {"realm_id", "install_id"},
    "adopt": {"install_id", "credential", "sort", "server_id", "dry_run"},
    "revoked": {"install_id", "realm_id", "reason", "server_name", "occurred_at"},
    "sync.status": _SCOPE | {"credential"},
    "sync.changes": _SCOPE | {"credential", "path"},
    "sync.pull": _SCOPE | _SYNC | {"credential"},
    "sync.publish": _SCOPE | _SYNC | {"agent_skills", "credential", "yes"},
    "sync.history": _SCOPE | {"limit", "cursor"},
    "sync.revert": _SCOPE | _SYNC | {"items", "all", "to", "yes"},
    "sync.resolve": _SCOPE | {"family", "key", "take", "expected_hold_revision", "dry_run", "yes"},
    "agents.show": _SCOPE | {"credential"},
    "agents.set": _SCOPE | {"credential", "agents", "workspace", "none", "expected_selection_revision", "dry_run"},
    "skills.list": _SCOPE,
    "skills.share": _SCOPE | {"pointer", "dry_run", "credential", "expected_share_revision"},
    "skills.sync": _SCOPE | {"pointer", "dry_run", "credential", "expected_link_revision"},
    "skills.settle": _SCOPE | {"pointer", "dry_run", "choice", "expected_link_revision"},
    "skills.put_back": _SCOPE | {"archived_to", "dry_run", "expected_kept_revision"},
}.items()}
#: request name -> the keys it is refused ``invalid_request`` without.
REALM_REQUIRED: dict[str, frozenset[str]] = {name: frozenset(fields) for name, fields in {
    "get": {"realm_id", "install_id"},
    "adopt": {"install_id", "server_id", "dry_run"},
    "revoked": {"install_id", "realm_id", "reason"},
    "sync.status": _SCOPE,
    "sync.changes": _SCOPE,
    "sync.pull": _SCOPE | _SYNC,
    "sync.publish": _SCOPE | _SYNC,
    "sync.history": _SCOPE,
    "sync.revert": _SCOPE | _SYNC,
    "sync.resolve": _SCOPE | {"family", "key", "take", "expected_hold_revision", "dry_run"},
    "agents.show": _SCOPE,
    "agents.set": _SCOPE | {"expected_selection_revision", "dry_run"},
    "skills.list": _SCOPE,
    "skills.share": _SCOPE | {"pointer", "dry_run"},
    "skills.sync": _SCOPE | {"pointer", "dry_run"},
    "skills.settle": _SCOPE | {"pointer", "dry_run"},
    "skills.put_back": _SCOPE | {"archived_to", "dry_run"},
}.items()}
#: ``runtime.realm.<request>`` -> its keys, sorted: what the serve manifest publishes.
REALM_PARAMS: dict[str, tuple[str, ...]] = {"runtime.realm." + name: tuple(sorted(f)) for name, f in REALM_FIELDS.items()}
REALM_REQUIRED_PARAMS: dict[str, tuple[str, ...]] = {"runtime.realm." + name: tuple(sorted(f)) for name, f in REALM_REQUIRED.items()}
