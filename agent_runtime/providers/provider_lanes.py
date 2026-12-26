"""Lane building: one Connections row per provider lane, with its status, kind, add-on, spend choice and the active lane."""

from __future__ import annotations

from typing import Optional

from .login_catalog import NOT_OFFERED
from .provider_access import (
    HIDDEN_LANES,
    READINESS_AUTH_FAILED,
    READINESS_NO_MODELS,
    READINESS_NOT_CONNECTED,
    READINESS_QUOTA_EXHAUSTED,
    READINESS_READY,
    READINESS_SIGNED_IN_UNVERIFIED,
    credential_issue,
    in_use,
    login_readiness,
)

__layer__ = "stores"
__all__ = [
    "active_provider_id",
    "provider_lanes",
]


def active_provider_id() -> Optional[str]:
    """The exact id of the provider a turn runs on now, by the CLI's own resolution
    (``hermes_cli.status._effective_provider_label`` before it turns the id into a label); None when
    unresolved or the resolution fails."""
    from hermes_cli.auth import AuthError, resolve_provider
    from hermes_cli.runtime_provider import resolve_requested_provider

    try:
        requested = resolve_requested_provider()
        try:
            effective = resolve_provider(requested)
        except AuthError:
            effective = requested
        if effective == "openrouter":
            from hermes_cli.config import get_env_value, load_config

            model_cfg = load_config().get("model")
            base_url = (model_cfg.get("base_url") or "").strip() if isinstance(model_cfg, dict) else ""
            if base_url or get_env_value("OPENAI_BASE_URL"):
                effective = "custom"
    except Exception:
        return None
    effective = str(effective or "").strip().lower()
    return effective if effective and effective != "auto" else None


_CONNECTION_STATUS = {
    READINESS_READY: "connected",
    READINESS_SIGNED_IN_UNVERIFIED: "connected",
    READINESS_NO_MODELS: "no_models",
    READINESS_NOT_CONNECTED: "not_connected",
}


def _connection_status(readiness: str, credentials: list[dict], logged_in: bool) -> str:
    """Only refused and spent lanes need the selected credential's more specific verdict."""
    from .api_key_check import API_KEY_CONTROL_CHARACTER

    if readiness not in {READINESS_AUTH_FAILED, READINESS_QUOTA_EXHAUSTED}:
        return _CONNECTION_STATUS.get(readiness, "needs_attention")
    health = in_use(credentials)["health"]
    if readiness == READINESS_AUTH_FAILED:
        return {"login_expired": "login_expired", API_KEY_CONTROL_CHARACTER: "key_hidden_character"}.get(
            health.get("reason"), "sign_in_again")
    if logged_in:
        return "out_of_usage"
    return {"rate_limited": "rate_limited", "exhausted": "usage_limit"}.get(health["state"], "needs_attention")


def _spends(source: Optional[dict]) -> Optional[dict]:
    """Only stored sources are choices. An absent preference is not what turns spend."""
    if not source or not source["effective"]:
        return None
    options = [{"id": s["id"], "label": s["label"]} for s in source["sources"] if s["present"]]
    return {"chosen_id": source["effective"], "options": options,
            "can_add": next((s["id"] for s in source["sources"] if not s["present"]), None)}


def _add_ons(dependencies: dict) -> dict[str, dict]:
    from .packs import pack_sizes

    rows = dependencies.get("providers", ())
    sizes = pack_sizes() if any(row["pack"] for row in rows) else {}
    offers = {}
    for row in rows:
        pack = row["pack"]
        size = sizes.get(pack["name"]) if pack else None
        available = size is not None if pack else row["installable"]
        offers[row["provider"]] = {
            "kind": "pack" if pack else "sdk", "missing": row["missing"], "extra": row["extra"],
            "needed_when": row["needed_when"], "pack": pack, "size_bytes": size,
            "installable": available, "phase": "needed" if available else "unavailable",
        }
    return offers


def provider_lanes(payload: dict, active_id: Optional[str]) -> list[dict]:
    """One row per provider lane, in Connections order: every credential pool, then every login no
    pool row holds, then every connectable catalog provider neither names; [HIDDEN_LANES] dropped.

    Each row: ``{id, name, origin, readiness, active, issue}`` — ``origin`` says which list made the
    lane (``credentials`` / ``login`` / ``catalog``: a ``catalog`` lane is only connectable), ``active``
    is true on the lane whose id is the provider turns run on, ``issue`` is ``{state, message}`` of the
    credential that keeps it from a turn, else null."""
    catalog = {row["id"]: row for row in payload.get("catalog") or ()}
    logins = {row["id"]: row for row in payload.get("auth_logins") or ()}
    pools = {row["id"]: row for row in payload["providers"]}
    add_ons = _add_ons(payload.get("dependencies", {}))
    lanes: list[dict] = []
    seen: set[str] = set()

    def _add(lane_id: str, origin: str, readiness: str, issue: Optional[dict], name: Optional[str]) -> None:
        # MUTATION: drop the HIDDEN_LANES test and test_each_lane_is_listed_once_and_hidden_ids_never reddens.
        if lane_id in HIDDEN_LANES or lane_id in seen:
            return
        seen.add(lane_id)
        descriptor = catalog.get(lane_id, {})
        methods = descriptor.get("browser_login_methods", [])
        offered = lane_id not in NOT_OFFERED
        accepts_key = offered and bool(descriptor.get("key_var")) or lane_id.startswith("custom:")
        logged_in = bool(logins.get(lane_id, {}).get("logged_in"))
        pool = pools.get(lane_id, {})
        credentials = pool.get("credentials", [])
        account = any(c["kind"] == "account" for c in credentials)
        kind = ("account" if methods or account or logged_in else "api_key" if accepts_key or not offered else "external")
        lanes.append({
            "id": lane_id,
            "name": descriptor.get("name") or name or lane_id,
            "status": _connection_status(readiness, credentials, logged_in),
            "kind": kind,
            "sign_in_methods": methods,
            "accepts_key": accepts_key,
            "can_sign_out": account or logged_in,
            "account_available": logins.get(lane_id, {}).get("logged_in"),
            "add_on": add_ons.get(lane_id) if offered else None,
            "spends": _spends(pool.get("credential_source")),
            "origin": origin,
            "readiness": readiness,
            # MUTATION: answer False here and test_the_active_lane_is_marked reddens.
            "active": lane_id == active_id,
            "issue": issue,
        })

    for row in payload["providers"]:
        _add(row["id"], "credentials", row["readiness"],
             credential_issue(row["readiness"], row["credentials"]), None)
    for login in logins.values():
        picker = (catalog.get(login["id"]) or {}).get("model_picker")
        _add(login["id"], "login", login_readiness(login["logged_in"], picker), None, login.get("name"))
    for row in catalog.values():
        # MUTATION: drop this and test_azure_is_not_offered lists it with nothing saved.
        if row["id"] in NOT_OFFERED and row["id"] != active_id:
            continue
        _add(row["id"], "catalog", READINESS_NOT_CONNECTED, None, row.get("name"))
    return lanes
