"""``hermes harness providers``: which providers, keys and logins this operator can see.

Separate because the visibility envelope is read by the launcher's model picker;
every probe here is failure-isolated.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Optional

from agent_runtime.upstream_doors import (
    classify_exhausted_status,
    configured_model_label,
    display_source,
    effective_provider_label,
    exhausted_until,
    first_env_value,
    format_exhausted_status,
    status_api_keys,
)

__layer__ = "stores"
__all__ = [
    "ACCESS_ATTENTION_REQUIRED",
    "ACCESS_READY",
    "ACCESS_REAUTHENTICATION_REQUIRED",
    "ACCESS_SIGN_IN_REQUIRED",
    "ACCESS_TEMPORARILY_UNAVAILABLE",
    "HIDDEN_LANES",
    "_TOKEN_PREVIEW_CHARS",
    "_credential_health",
    "_credential_token_preview",
    "_provider_visibility_api_keys",
    "_provider_visibility_auth_logins",
    "_provider_visibility_catalog",
    "_provider_visibility_environment",
    "_record_visibility_block",
    "build_provider_visibility",
    "login_readiness",
    "provider_access",
    "provider_readiness",
    "refused_tokens",
]

logger = logging.getLogger(__name__)


def _credential_health(entry) -> dict:
    """Typed health for one pooled credential, derived from the SAME upstream
    classification the human `hermes auth list` uses — reused, never
    re-implemented, so there is exactly one authority on what "401 vs 429 vs
    dead" means. A healthy credential carries no annotation; an exhausted one
    is split into auth_failed / rate_limited / exhausted with the retry window;
    a dead credential (which the human list renders with NO marker — a latent
    "looks healthy" bug) is surfaced explicitly.
    """
    from agent.credential_pool import STATUS_DEAD, STATUS_EXHAUSTED

    last_status = getattr(entry, "last_status", None)
    if last_status not in {STATUS_EXHAUSTED, STATUS_DEAD}:
        return {"state": "healthy"}

    message = format_exhausted_status(entry).strip()
    if last_status == STATUS_DEAD:
        return {
            "state": "dead",
            "code": getattr(entry, "last_error_code", None),
            "reason": getattr(entry, "last_error_reason", None),
            "retry_at": None,
            "message": message or "credential dead (re-auth required)",
        }

    label, retryable = classify_exhausted_status(entry)
    state = {"auth failed": "auth_failed", "rate-limited": "rate_limited"}.get(
        label, "exhausted"
    )
    return {
        "state": state,
        "code": getattr(entry, "last_error_code", None),
        "reason": getattr(entry, "last_error_reason", None),
        "retry_at": exhausted_until(entry) if retryable else None,
        "message": message,
    }


#: How many trailing characters of a credential a preview may show. Matches the
#: dashboard's existing rule (`web_server.py::_truncate_token`), deliberately
#: SHORTER than its 6 because this payload is consumed by a GUI that only needs
#: to tell two keys apart, not to identify one out of context.
_TOKEN_PREVIEW_CHARS = 4


def _credential_token_preview(entry) -> Optional[str]:
    """``…abcd`` — the last few characters of a pooled credential, or None.

    This is the ONLY function in the provider-visibility payload that reads a
    credential value, and it is written so that no input can make it emit more
    than [_TOKEN_PREVIEW_CHARS] characters:

    * a value shorter than 2× the preview length yields None rather than a
      short secret rendered nearly whole — a 6-character key must not become
      its own preview;
    * a non-string (the Entra-ID bearer *callable*, for instance) yields None
      and is NEVER invoked;
    * every failure path yields None.

    A preview is not a fallback for an absent value: absence is None, and the
    client renders "no preview" rather than an empty-looking secret.
    """
    try:
        raw = getattr(entry, "access_token", None)
        if not isinstance(raw, str):
            return None
        value = raw.strip()
        if len(value) < _TOKEN_PREVIEW_CHARS * 2:
            return None
        return f"…{value[-_TOKEN_PREVIEW_CHARS:]}"
    except Exception:
        return None


#: The health states that say a TOKEN was refused, not a window spent: a dead
#: grant, or a 401/403 the pool classified ``auth failed``. A 429 is a fact about
#: the account's window and never makes a sibling profile's copy read expired.
_REFUSED_STATES = {"dead": 2, "auth_failed": 1}


def _token_digest(token) -> Optional[str]:
    """sha256 of a credential, compared in memory only and never emitted."""
    if not isinstance(token, str) or not token.strip():
        return None
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def _namespace_auth_stores() -> list[tuple[str, dict]]:
    """``(profile, auth.json)`` for the namespace root and every profile under it.

    Read as plain JSON (never ``load_pool``, which binds to ONE home and may
    write); an unreadable store is skipped. A host secure store (the phone
    edition) has no sibling profiles on disk, so it answers nothing.
    """
    from agent_runtime.store import secret_files
    from hermes_constants import get_default_hermes_root, get_hermes_home

    if secret_files.bound():
        return []
    root = get_default_hermes_root(home=get_hermes_home())
    paths: list[tuple[str, Path]] = [("root", root / "auth.json")]
    profiles = root / "profiles"
    if profiles.is_dir():
        paths += [(child.name, child / "auth.json") for child in sorted(profiles.iterdir()) if child.is_dir()]
    stores = []
    for profile, path in paths:
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict) and isinstance(raw.get("credential_pool"), dict):
            stores.append((profile, raw))
    return stores


def refused_tokens(provider: str, stores: Optional[list[tuple[str, dict]]] = None) -> dict[str, dict]:
    """``{token digest: {state, code, profile}}`` — the worst refusal any profile
    under the namespace root recorded for each of ``provider``'s tokens
    (RT-CONNECTIONS-SHOWS-EXPIRED-LOGIN-CONNECTED).

    One token copied into several profiles' ``.env`` is one credential: the pool
    that tried it and was refused is the only one that knows, so every other
    profile's pool kept reading it healthy. The state is read through
    [_credential_health], the one classification of a pooled entry.
    """
    from agent.credential_pool import PooledCredential

    worst: dict[str, dict] = {}
    for profile, raw in _namespace_auth_stores() if stores is None else stores:
        entries = raw["credential_pool"].get(provider)
        for payload in entries if isinstance(entries, list) else ():
            if not isinstance(payload, dict):
                continue
            digest = _token_digest(payload.get("access_token"))
            if digest is None:
                continue
            try:
                health = _credential_health(PooledCredential.from_dict(provider, payload))
            except Exception:
                continue
            rank = _REFUSED_STATES.get(health["state"], 0)
            held = worst.get(digest)
            if rank and (held is None or rank > _REFUSED_STATES[held["state"]]):
                worst[digest] = {"state": health["state"], "code": health.get("code"), "profile": profile}
    return worst


def _login_expired(health: dict, refusal: dict) -> dict:
    """A static env token some profile's pool refused: expired, whatever this pool read."""
    return {
        "state": "dead",
        "code": refusal.get("code") if refusal.get("code") is not None else health.get("code"),
        "reason": "login_expired",
        "retry_at": None,
        "message": f"Login expired — sign in again (refused in profile {refusal['profile']})",
    }


def _folded_health(entry, refused: dict[str, dict]) -> dict:
    """[_credential_health], with an ``env:*`` token any sibling profile refused read as expired."""
    health = _credential_health(entry)
    if not str(getattr(entry, "source", "") or "").startswith("env:"):
        return health
    refusal = refused.get(_token_digest(getattr(entry, "access_token", None)) or "")
    return _login_expired(health, refusal) if refusal else health


#: A provider's readiness words (row RT-FU-ETERNIA-READS-EACH-PROVIDERS-READINESS-FROM-THE-PROVIDER-LIST):
#: Hermes' one answer to "can a turn run on this provider now", which Eternia shows on every page.
READINESS_READY = "ready"
READINESS_SIGNED_IN_UNVERIFIED = "signed_in_unverified"
READINESS_NO_MODELS = "no_models"
READINESS_QUOTA_EXHAUSTED = "quota_exhausted"
READINESS_AUTH_FAILED = "auth_failed"
READINESS_NOT_CONNECTED = "not_connected"

#: A credential's health state -> the readiness it gives its provider when it is the one turns spend.
_HEALTH_READINESS = {
    "exhausted": READINESS_QUOTA_EXHAUSTED,
    "rate_limited": READINESS_QUOTA_EXHAUSTED,
    "auth_failed": READINESS_AUTH_FAILED,
    "dead": READINESS_AUTH_FAILED,  # a dead grant, and a login some profile refused (``_login_expired``)
}


def _in_use(credentials: list[dict]) -> dict:
    """The credential turns spend: the selected one, else the first."""
    return next((c for c in credentials if c.get("selected")), credentials[0])


def _catalog_readiness(model_picker: Optional[dict]) -> str:
    """A signed-in provider's readiness, judged by its model-picker catalog alone."""
    mode = (model_picker or {}).get("catalog_mode")
    if mode == "verified":
        return READINESS_READY if model_picker.get("model_ids") else READINESS_NO_MODELS
    if mode == "unavailable":
        return READINESS_NO_MODELS
    return READINESS_SIGNED_IN_UNVERIFIED


def provider_readiness(credentials: list[dict], model_picker: Optional[dict]) -> str:
    """One provider's readiness, from its credentials' folded health and its model-picker catalog.

    The credential turns spend (the selected one, else the first) decides first: spent or rate
    limited is ``quota_exhausted``, refused or expired is ``auth_failed``; a provider with no
    credential is ``not_connected``. A healthy one is then judged by its catalog: a ``verified`` catalog with
    models is ``ready``, with none (or an ``unavailable`` one) ``no_models``, and a ``reference`` or
    unknown catalog ``signed_in_unverified`` (listed models this account is not verified to reach)."""

    if not credentials:
        return READINESS_NOT_CONNECTED
    verdict = _HEALTH_READINESS.get(_in_use(credentials)["health"]["state"])
    return verdict if verdict is not None else _catalog_readiness(model_picker)


def login_readiness(logged_in: bool, model_picker: Optional[dict]) -> str:
    """A login-only lane's readiness: its login's own state, then its catalog like a healthy credential.

    A signed-in singleton login (Nous, Codex, Qwen, MiniMax with no pool row) reads signed in;
    only a login that is not signed in is ``not_connected``."""
    # MUTATION: answer READINESS_NOT_CONNECTED always and test_a_logged_in_login_only_lane_reads_signed_in reddens.
    return _catalog_readiness(model_picker) if logged_in else READINESS_NOT_CONNECTED


#: Provider ids never listed as a lane, connected or not (owner 2026-11-16,
#: MC-PROVIDER-CONNECTIONS-HIDE-CLAUDE-CODE-AND-COMMANDCODE): ``claude-code`` reuses an installed
#: Claude Code app's sign-in, which the Anthropic Account connection never borrows, and
#: ``commandcode-anthropic`` is the CommandCode gateway's Claude endpoint. Exact ids: ``anthropic``
#: stays listed.
HIDDEN_LANES = frozenset({"claude-code", "commandcode-anthropic"})

#: The whole runtime's access word, from its lanes' readiness: can any turn run at all, and if not, why.
ACCESS_READY = "ready"
ACCESS_REAUTHENTICATION_REQUIRED = "reauthentication_required"
ACCESS_TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
ACCESS_ATTENTION_REQUIRED = "attention_required"
ACCESS_SIGN_IN_REQUIRED = "sign_in_required"

_USABLE = {READINESS_READY, READINESS_SIGNED_IN_UNVERIFIED}


def provider_access(lanes: list[dict]) -> str:
    """``ready`` when some lane can take a turn; else the most actionable reason none can:
    a refused sign-in, then a spent quota, then a signed-in lane with no models, else sign in."""
    words = {lane["readiness"] for lane in lanes}
    # MUTATION: drop this line and test_the_runtime_access_word_names_why_no_turn_can_run reddens.
    if words & _USABLE:
        return ACCESS_READY
    for word, access in ((READINESS_AUTH_FAILED, ACCESS_REAUTHENTICATION_REQUIRED),
                         (READINESS_QUOTA_EXHAUSTED, ACCESS_TEMPORARILY_UNAVAILABLE),
                         (READINESS_NO_MODELS, ACCESS_ATTENTION_REQUIRED)):
        if word in words:
            return access
    return ACCESS_SIGN_IN_REQUIRED


def _credential_issue(readiness: str, credentials: list[dict]) -> Optional[dict]:
    """``{state, message}`` of the credential that keeps a pool lane from a turn, else None.
    It is the credential turns spend, the one whose health decided a spent or refused readiness."""
    # MUTATION: return None always and test_a_spent_or_refused_lane_carries_its_issue reddens.
    if readiness not in (READINESS_QUOTA_EXHAUSTED, READINESS_AUTH_FAILED):
        return None
    health = _in_use(credentials)["health"]
    return {"state": health["state"], "message": health.get("message") or ""}


def _active_provider_id() -> Optional[str]:
    """The exact id of the provider a turn runs on now, by the CLI's own resolution
    (``hermes_cli.status._effective_provider_label`` before it turns the id into a label)."""
    from hermes_cli.auth import AuthError, resolve_provider
    from hermes_cli.runtime_provider import resolve_requested_provider

    try:
        requested = resolve_requested_provider()
    except Exception:
        return None
    try:
        effective = resolve_provider(requested)
    except AuthError:
        effective = requested
    if effective == "openrouter":
        try:
            from hermes_cli.config import get_env_value, load_config

            model_cfg = load_config().get("model")
            base_url = (model_cfg.get("base_url") or "").strip() if isinstance(model_cfg, dict) else ""
            if base_url or get_env_value("OPENAI_BASE_URL"):
                effective = "custom"
        except Exception:
            pass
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
    health = _in_use(credentials)["health"]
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


def _provider_lanes(payload: dict, active_id: Optional[str]) -> list[dict]:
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
        accepts_key = bool(descriptor.get("key_var")) or lane_id.startswith("custom:")
        logged_in = bool(logins.get(lane_id, {}).get("logged_in"))
        pool = pools.get(lane_id, {})
        credentials = pool.get("credentials", [])
        account = any(c["kind"] == "account" for c in credentials)
        kind = ("account" if methods or account or logged_in else "api_key" if accepts_key else "external")
        lanes.append({
            "id": lane_id,
            "name": descriptor.get("name") or name or lane_id,
            "status": _connection_status(readiness, credentials, logged_in),
            "kind": kind,
            "sign_in_methods": methods,
            "accepts_key": accepts_key,
            "key_modes": descriptor.get("auth_modes", []),
            "can_sign_out": account or logged_in,
            "account_available": logins.get(lane_id, {}).get("logged_in"),
            "add_on": add_ons.get(lane_id),
            "spends": _spends(pool.get("credential_source")),
            "origin": origin,
            "readiness": readiness,
            # MUTATION: answer False here and test_the_active_lane_is_marked reddens.
            "active": lane_id == active_id,
            "issue": issue,
        })

    for row in payload["providers"]:
        _add(row["id"], "credentials", row["readiness"],
             _credential_issue(row["readiness"], row["credentials"]), None)
    for login in logins.values():
        picker = (catalog.get(login["id"]) or {}).get("model_picker")
        _add(login["id"], "login", login_readiness(login["logged_in"], picker), None, login.get("name"))
    for row in catalog.values():
        _add(row["id"], "catalog", READINESS_NOT_CONNECTED, None, row.get("name"))
    return lanes


def _record_visibility_block(payload: dict, name: str, builder) -> None:
    """Build one failure-isolated ``provider_visibility`` block, and NAME the
    failure when the builder raises.

    The isolation itself is load-bearing (a broken status probe must never break
    the credential payload the launcher's model switcher depends on), but until
    EG-6.1 the isolator was a bare ``except Exception: pass`` and an absent block
    meant TWO things: "this hermes is too old to emit it" or "this hermes tried
    and the builder threw". The `catalog` block made that worst: it exists
    precisely to separate "never configured" from "configured and dead", so a
    silent drop fell the client back into the indistinguishable rendering the
    block was added to end.

    So a raise records ``block_errors[name] = <ExceptionClass>`` — the class NAME
    only, never ``str(exc)``, the same disclosure rule
    ``usage_lanes.detect.usage_failure`` and [_credential_token_preview] follow: a status
    probe's message can carry a resolved key, a URL or a header.

    ``block_errors`` is written ONLY when something actually threw. A healthy
    build carries no such key at all, so the three wire states stay distinct:
    block present (built), block absent with no ``block_errors`` (old hermes /
    never emitted), block absent and named in ``block_errors`` (this hermes
    tried and failed).
    """
    try:
        value = builder()
    except Exception as exc:  # class name only, block isolated
        payload.setdefault("block_errors", {})[name] = type(exc).__name__
        return
    payload[name] = value


def _provider_visibility_catalog() -> list[dict]:
    """The `catalog` block: every CONNECTABLE provider, credential or not.

    Failure-isolated by its caller like every other v2 block. See
    `agent_runtime.providers.login_catalog.provider_login_catalog` for why this exists —
    in one line: without it a client cannot distinguish "never configured" from
    "configured and dead", because both render as an absence of usable models.
    """
    from agent_runtime.providers import provider_login_catalog
    from agent_runtime.providers import supports_browser_login, browser_login_methods

    # The machine sign-in methods are the transport's to advertise, so they are
    # decorated here, on the one producer the Launcher reads, not in the catalog.
    return [
        {
            **row,
            "browser_login": supports_browser_login(row["id"]),
            "browser_login_methods": browser_login_methods(row["id"]),
        }
        for row in provider_login_catalog()
    ]


def _lift_reopened_cooldowns(pool, entries: list, provider: str = "") -> list:
    """Clear a cooldown that has elapsed or (Codex) reopened early before reporting it.

    Live 2026-10-15: Connections showed a ChatGPT/Codex credential "Temporarily
    limited" until 2026-10-21 while its usage read healthy and a turn answered at once.
    A cooldown is only lifted where a credential is SELECTED (upstream's
    ``_available_entries(clear_expired=True)``, with its throttled quota probe); this read
    never selected, so it reported a stale window for days. The same public lift
    ``select()`` performs (``CredentialPool.lift_reopened_cooldowns``), run only when an
    entry is in cooldown; a failure keeps the rows as read and is logged with the provider
    id (``provider_cooldown_lift_failed``) — this read may run a Codex quota probe.
    """
    from agent.credential_pool import STATUS_EXHAUSTED

    if not any(getattr(entry, "last_status", None) == STATUS_EXHAUSTED for entry in entries):
        return entries
    try:
        pool.lift_reopened_cooldowns()
        from .credential_source import visible_entries

        return visible_entries(provider, pool.entries())
    except Exception as exc:
        logger.warning("provider_cooldown_lift_failed provider=%s error=%s", provider or "-", type(exc).__name__,
                       exc_info=True)
        return entries


def _credential_source(provider: str) -> Optional[dict]:
    """``{chosen, effective, sources}`` for a provider ``PROVIDER_CREDENTIAL_SOURCES`` declares, else
    None — the ONE fact a client reads for "which stored credential do turns spend", so it never
    infers it from pool rows (the unchosen family can be pruned or benched). A raise reads as None:
    it never breaks the credential payload."""
    try:
        from agent_runtime.providers import credential_source_block

        return credential_source_block(provider)
    except Exception:
        return None


def pool_provider_ids() -> set[str]:
    """The exact pool names listed by this home, including configured custom pools."""
    from agent.credential_pool import list_custom_pool_providers
    from hermes_cli.auth import PROVIDER_REGISTRY

    return {*PROVIDER_REGISTRY, "openrouter", *list_custom_pool_providers()}


def build_provider_visibility() -> dict:
    """Typed, machine-readable snapshot of every credential pool — the contract
    the Launcher's provider/model surfaces consume instead of scraping the
    human `hermes auth list` table. Mirrors that command's provider iteration
    (skips empty pools, marks the selected credential) but emits structure, not
    prose, so a present-but-failing credential is never indistinguishable from
    an absent one.
    """
    from agent.credential_pool import load_pool
    from .anthropic_source import entry_family
    from .credentials import credential_write_refusal, owned_pools, owns_credential_home
    from .credential_source import visible_entries
    from .login_catalog import provider_disabled

    providers_out = []
    stores: Optional[list] = None
    for provider in sorted(pool_provider_ids()):
        if provider_disabled(provider):
            continue  # never even read a switched-off provider's credential source
        pool = load_pool(provider)
        # fork: a borrowed CLI login is never Eternia's connection (RT-ANTHROPIC-ACCOUNT-NEVER-BORROWS-CLAUDE-CODE-LOGIN)
        entries = visible_entries(provider, pool.entries())
        if not entries:
            continue
        entries = _lift_reopened_cooldowns(pool, entries, provider)
        current = pool.peek()
        refused: dict[str, dict] = {}
        if any(str(getattr(entry, "source", "") or "").startswith("env:") for entry in entries):
            try:
                stores = _namespace_auth_stores() if stores is None else stores
                refused = refused_tokens(provider, stores)
            except Exception:  # the fold only darkens a row; it never breaks the payload
                logger.warning("provider_token_fold_failed provider=%s", provider, exc_info=True)
        credentials = []
        for idx, entry in enumerate(entries, start=1):
            credentials.append(
                {
                    "id": entry.id,
                    "kind": (entry_family(entry) if provider == "anthropic"
                             else "api_key" if entry.auth_type == "api_key" else "account"),
                    "index": idx,
                    "label": entry.label,
                    "auth_type": entry.auth_type,
                    "source": display_source(entry.source),
                    "selected": current is not None and entry.id == current.id,
                    "health": _folded_health(entry, refused),
                    # Last-4 only, matching the dashboard's existing preview
                    # rule. Enough to tell two keys apart in a UI; never enough
                    # to use. See _credential_token_preview for why this is the
                    # only shape allowed anywhere near this payload.
                    "token_preview": _credential_token_preview(entry),
                }
            )
        providers_out.append({"id": provider, "credentials": credentials,
                              "credential_source": _credential_source(provider)})
    payload: dict = {
        "schema": "hermes.provider_visibility/v2",
        "providers": providers_out,
    }
    if providers_out:
        pools = owned_pools() if owns_credential_home() else {}
        for row in providers_out:
            for credential in row["credentials"]:
                credential["removable"] = credential_write_refusal(
                    pools, row["id"], credential["id"], removing=True) is None
    # v2 additions (transport plan W4): the fields the launcher used to
    # scrape out of the human `hermes status` ◆-box — model/provider, API-key
    # presence (upstream's `status_auth._API_KEYS` is the box's own registry,
    # read directly so this cannot drift from it), and OAuth login state. Each block is
    # failure-isolated: a broken import or status probe drops the block, it
    # NEVER breaks the credential payload above (which the launcher's model
    # switcher depends on). Consumers treat an absent block as "fall back to
    # the scrape", exactly like a v1 hermes — and since EG-6.1 a block that
    # dropped because its builder RAISED is named in `block_errors` by exception
    # class, so absence no longer means two things. See
    # [_record_visibility_block].
    _record_visibility_block(payload, "environment", _provider_visibility_environment)
    _record_visibility_block(payload, "api_keys", _provider_visibility_api_keys)
    _record_visibility_block(payload, "auth_logins", _provider_visibility_auth_logins)
    from agent_runtime.install_roots import runs_here

    if runs_here("agent_runtime.providers.local_llama"):
        from agent_runtime.providers import local_llama_catalog_visibility

        _record_visibility_block(payload, "local_llama", local_llama_catalog_visibility)
    # The `catalog` block (plan PL-1). Additive and failure-isolated exactly
    # like the three blocks above, and — deliberately — WITHOUT a schema bump.
    #
    # Decided out loud at PL-1: the schema string stays
    # `hermes.provider_visibility/v2`. Every consumer feature-detects blocks
    # rather than reading the version (the Launcher decides "v2" by the
    # presence of `environment`, and never reads `schema` at all), so a bump
    # buys no consumer behaviour; meanwhile the string IS pinned by tests, one
    # of which was left stale and red by the v1→v2 bump. A version string
    # nothing branches on is a change-detector, so the additive-key path — the
    # one the plan names as preferred when a consumer pins the string — is
    # taken. `catalog` present ⇒ this hermes can name connectable providers.
    _record_visibility_block(payload, "catalog", _provider_visibility_catalog)
    # Each provider's readiness reads the catalog row's model picker built just above (one live
    # Codex catalog read, not two); a dropped catalog block reads as an unknown catalog.
    pickers = {row["id"]: row.get("model_picker") for row in payload.get("catalog") or ()}
    for row in providers_out:
        # MUTATION: judge every provider ``ready`` and test_each_provider_reads_back_its_readiness reddens.
        row["readiness"] = provider_readiness(row["credentials"], pickers.get(row["id"]))
    # The `dependencies` block (owner ruling 2026-10-15): which providers this
    # interpreter cannot run for lack of their SDK, and the one extra that fixes
    # each — a Connections row's warning and its install action. Additive and
    # failure-isolated like the blocks above.
    from agent_runtime.providers import provider_dependency_report
    _record_visibility_block(payload, "dependencies", provider_dependency_report)
    # Every lane's readiness, the active one and the runtime's access word
    # (RT-FU-THE-PROVIDER-LIST-GIVES-EVERY-LANE-ITS-READINESS-ACTIVE-ISSUE-AND-ACCESS): read from the
    # blocks above, so Eternia derives none of them. Additive and failure-isolated like every block.
    try:
        active_id = _active_provider_id()
    except Exception:
        active_id = None
    payload["active_provider_id"] = active_id
    _record_visibility_block(payload, "lanes", lambda: _provider_lanes(payload, active_id))
    if "lanes" in payload:
        payload["access"] = provider_access(payload["lanes"])
    return payload


def _provider_visibility_environment() -> dict:
    try:
        from hermes_cli.config import load_config

        config = load_config()
    except Exception:
        config = {}
    return {
        "model": configured_model_label(config),
        "provider": effective_provider_label(),
    }


def _provider_visibility_api_keys() -> list[dict]:
    """The status box's API-key rows, in its order: upstream's ``_API_KEYS``
    registry, then Anthropic, which the box renders last through the dedicated
    lookup (it also resolves OAuth tokens)."""
    from hermes_cli.auth import get_anthropic_key

    out = [
        {"name": name, "configured": bool(first_env_value(env_ref))}
        for name, env_ref in status_api_keys().items()
    ]
    key = get_anthropic_key()
    out.append({"name": "Anthropic", "configured": bool(key), "expired": _anthropic_key_refused(key)})
    return out


def _anthropic_key_refused(key) -> bool:
    """True when some profile under the root recorded the resolved Anthropic key refused —
    presence alone read a May env token "configured" while every turn on it failed."""
    digest = _token_digest(key)
    if digest is None:
        return False
    try:
        return digest in refused_tokens("anthropic")
    except Exception:
        logger.warning("provider_token_fold_failed provider=anthropic", exc_info=True)
        return False


def _provider_visibility_auth_logins() -> list[dict]:
    from hermes_cli.auth import (
        get_codex_auth_status,
        get_minimax_oauth_auth_status,
        get_nous_auth_status,
        get_qwen_auth_status,
    )
    from agent_runtime.providers import provider_disabled

    logins: list[dict] = []
    for provider_id, name, probe in (
        ("nous", "Nous Portal", get_nous_auth_status),
        ("openai-codex", "OpenAI Codex", get_codex_auth_status),
        ("qwen-oauth", "Qwen", get_qwen_auth_status),
        ("minimax-oauth", "MiniMax", get_minimax_oauth_auth_status),
    ):
        if provider_disabled(provider_id):
            continue  # a switched-off provider's login is never probed (RT-FU-A-SWITCHED-OFF-PROVIDER-STAYS-OUT-OF-THE-PROVIDER-LISTS-SIGN-INS)
        try:
            status = probe() or {}
        except Exception:
            status = {}
        entry: dict = {"id": provider_id, "name": name, "logged_in": bool(status.get("logged_in"))}
        refreshed = status.get("last_refresh")
        if refreshed:
            entry["refreshed_at"] = str(refreshed)
        logins.append(entry)
    return logins
