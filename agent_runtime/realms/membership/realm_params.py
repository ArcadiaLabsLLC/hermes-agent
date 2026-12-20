"""The keys each reviewed realm request honours: the one table the request check and the serve manifest read.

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
    "sync.pull": _SCOPE | _SYNC | {"credential"},
    "sync.publish": _SCOPE | _SYNC | {"credential", "yes"},
    "sync.history": _SCOPE | {"limit", "cursor"},
    "sync.revert": _SCOPE | _SYNC | {"items", "all", "to", "yes"},
    "sync.resolve": _SCOPE | {"family", "key", "take", "expected_hold_revision", "dry_run", "yes"},
    "agents.show": _SCOPE | {"credential"},
    "agents.set": _SCOPE | {"credential", "agents", "workspace", "none", "expected_selection_revision", "dry_run"},
    "skills.list": _SCOPE,
    "skills.share": _SCOPE | {"pointer", "dry_run", "credential", "expected_share_revision"},
}.items()}
#: ``runtime.realm.<request>`` -> its keys, sorted: what the serve manifest publishes.
REALM_PARAMS: dict[str, tuple[str, ...]] = {"runtime.realm." + name: tuple(sorted(f)) for name, f in REALM_FIELDS.items()}
