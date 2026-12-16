"""List, usage, refresh and sign-out for ``runtime.provider.*`` — upstream's code, projected.

Every function here calls the one existing implementation and shapes its answer
for the wire; none decides anything an upstream function already decides:

* list      -> ``build_provider_visibility`` (the real catalog + pools + logins,
               the envelope ``hermes harness providers --json`` already emits)
* usage     -> ``agent.account_usage.fetch_account_usage``; Nous through the two
               public halves of upstream's own ``/usage`` path
* refresh   -> ``hermes auth refresh`` (``auth_refresh_command``), whose pool
               refresh dispatches to the per-provider refreshers
* sign-out  -> ``hermes auth logout`` (``auth_logout_command``)
* env token -> upstream's ``env:*`` removal (``remove_env_value`` + the pool's
               ``remove_index``), run once per home whose ``.env`` sets the variable

No credential value crosses this module's return: usage drops the snapshot's
``raw`` body, refresh and sign-out answer with booleans, and a raised error is
reported by class name only (the ``provider_visibility`` disclosure rule).
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any

__layer__ = "stores"

__all__ = [
    "ProviderRefused",
    "provider_env_token_remove",
    "provider_list",
    "provider_credential_remove",
    "provider_refresh",
    "provider_reset",
    "provider_signout",
    "provider_source_set",
    "provider_usage",
]


class ProviderRefused(Exception):
    """A refusal with a closed ``reason``; ``message`` is upstream's operator text."""

    def __init__(self, reason: str, message: str = "", **data: Any) -> None:
        super().__init__(reason)
        self.reason = reason
        self.message = message
        self.data = data


def provider_list() -> dict:
    from agent_runtime.providers.visibility import build_provider_visibility

    return build_provider_visibility()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _window_view(w: Any) -> dict:
    return {"label": w.label, "used_percent": w.used_percent, "reset_at": _iso(w.reset_at), "detail": w.detail,
            "scope": w.scope}


#: ``unavailable_reason`` of a provider hermes has no usage report for.
USAGE_NO_SOURCE = "no_usage_source"
#: ``unavailable_reason`` of a signed-in provider WITH a usage fetcher whose read answered nothing (refused,
#: timed out, a token that did not resolve): upstream swallows the cause, so only the fact travels
#: (RT-USAGE-READ-FAILURE-SAYS-NO-USAGE-SOURCE). Both words reach Eternia through the generated mirror
#: ``tests/fixtures/provider_usage_unavailable_reasons.json``.
USAGE_READ_FAILED = "usage_read_failed"
#: The providers upstream's ``agent.account_usage.fetch_account_usage`` has a built-in usage fetcher for:
#: its None for one of these is a read that failed. Held here because upstream publishes no "has a
#: fetcher" accessor and its table (``_USAGE_FETCHERS``) is private (row
#: RT-FU-THE-FORK-PLUGINS-REACH-HERMES-CORE-ONLY-THROUGH-ITS-PUBLIC-DOORS);
#: ``tests/agent_runtime/test_serve_rpc_provider.py`` compares it with upstream's table, so an upstream
#: merge that adds a fetcher reds that test, not the reason Eternia shows.
USAGE_FETCHER_PROVIDERS = frozenset({"anthropic", "openai-codex", "openrouter"})


def _usage_view(provider: str, snapshot: Any, *, reason: str = USAGE_NO_SOURCE) -> dict:
    from agent_runtime.providers.account_render import account_view

    if snapshot is None:
        return {"account": account_view(provider, snapshot), "provider": provider, "available": False, "unavailable_reason": reason}
    return {
        "provider": snapshot.provider,
        "account": account_view(provider, snapshot),
        "available": bool(snapshot.available),
        "source": snapshot.source,
        "title": snapshot.title,
        "plan": snapshot.plan,
        "fetched_at": _iso(snapshot.fetched_at),
        "windows": [_window_view(w) for w in snapshot.windows],
        "details": list(snapshot.details),
        "unavailable_reason": snapshot.unavailable_reason,
    }


def _nous_snapshot() -> Any:
    from agent_runtime.providers.account_metadata import nous_usage_snapshot

    return nous_usage_snapshot()


def provider_usage(provider: str) -> dict:
    """The account's limits and rate-limit windows, or ``available: false``.

    Every view carries ``credential_source`` (``list``'s block, null off the table); while the API
    key is the effective source it also carries ``plan_windows``, the Account's plan windows read
    with the stored grant (``agent_runtime/providers/usage_source.py``)."""
    from agent.account_usage import fetch_account_usage

    from agent_runtime.providers.usage_source import sourced_usage

    if provider == "nous":
        try:
            snapshot = _nous_snapshot()
        except Exception as exc:  # fail open like upstream's /usage, class name only
            return _usage_view(provider, None) | {"unavailable_reason": type(exc).__name__,
                                                   "credential_source": None}
        sourced = None
    else:
        sourced = sourced_usage(provider, lambda: fetch_account_usage(provider))
        snapshot = sourced.snapshot
    from agent_runtime.providers.account_metadata import usage_snapshot

    snapshot = usage_snapshot(provider, snapshot)
    view = _usage_view(provider, snapshot, reason=_missing_usage_reason(provider) if snapshot is None else USAGE_NO_SOURCE)
    view["credential_source"] = sourced.credential_source if sourced else None
    if sourced is not None and sourced.spends_api_key:
        view["plan_windows"] = [_window_view(w) for w in getattr(sourced.plan, "windows", ())]
    return view


def _missing_usage_reason(provider: str) -> str:
    """Why a provider answered no usage snapshot: a signed-in provider with a fetcher had a read fail;
    any other has no usage source."""
    has_fetcher = str(provider or "").strip().lower() in USAGE_FETCHER_PROVIDERS
    # MUTATION: answer USAGE_NO_SOURCE always and test_a_signed_in_provider_whose_read_failed_says_so reds.
    return USAGE_READ_FAILED if has_fetcher and _signed_in(provider) else USAGE_NO_SOURCE


def _known(provider: str) -> None:
    from hermes_cli.auth import is_known_auth_provider

    if not is_known_auth_provider(provider):
        raise ProviderRefused("provider_unknown", provider=provider)


def _editable_pool(provider: str, credential: str | None, *, removing: bool = False):
    """Under the auth lock, resolve only ids listed for this home, never labels or display indices."""
    from agent.credential_pool import load_pool

    from .credential_source import visible_entries
    from .credentials import credential_write_refusal, owned_pools, owns_credential_home
    from .login_catalog import provider_disabled
    from .visibility import HIDDEN_LANES, pool_provider_ids

    if not owns_credential_home():
        raise ProviderRefused("credential_scope_mismatch")
    if provider not in pool_provider_ids() or provider in HIDDEN_LANES or provider_disabled(provider):
        raise ProviderRefused("provider_unknown")
    pool = load_pool(provider)
    entries = pool.entries()
    targets = [e for e in visible_entries(provider, entries) if credential is None or e.id == credential]
    if not targets:
        raise ProviderRefused("credential_unknown" if credential is not None else "no_credential")
    pools = owned_pools()
    for entry in targets:
        refusal = credential_write_refusal(pools, provider, entry.id, removing=removing)
        if refusal:
            raise ProviderRefused(refusal)
    return pool, targets


def provider_reset(provider: str, credential: str | None = None) -> dict:
    """Check again clears local cooldowns. It spends no grant and never resets a hidden login."""
    from agent_runtime.upstream_doors import auth_store_lock

    with auth_store_lock():
        pool, targets = _editable_pool(provider, credential)
        if credential is None and len(targets) == len(pool.entries()):
            count = pool.reset_statuses()
        else:
            count = sum(pool.reset_status(entry.id) is not None for entry in targets)
    return {"provider": provider, "credential": credential, "reset_count": count}


def provider_credential_remove(provider: str, credential: str) -> dict:
    """Remove one visible row and its seed, using upstream's registered source cleanup."""
    from agent.credential_pool import load_pool
    from agent.credential_sources import find_removal_step
    from hermes_cli.auth import suppress_credential_source

    from agent_runtime.upstream_doors import auth_store_lock

    with auth_store_lock():
        pool, (entry,) = _editable_pool(provider, credential, removing=True)
        index, matched, _ = pool.resolve_target(credential)
        if matched is None or matched.id != credential or index is None:
            raise ProviderRefused("credential_unknown")
        step = find_removal_step(provider, entry.source)
        if step is not None:
            result = step.remove_fn(provider, entry)
            if result.suppress:
                suppress_credential_source(provider, entry.source)
        pool.remove_index(index)
        if any(e.id == credential for e in load_pool(provider).entries()):
            raise ProviderRefused("credential_remove_failed")
    return {"provider": provider, "credential": credential, "removed": True}


def provider_refresh(provider: str, credential: str | None = None) -> dict:
    """Force one pooled OAuth grant to rotate (``hermes auth refresh``)."""
    from hermes_cli.auth_commands import auth_refresh_command

    _known(provider)
    try:
        auth_refresh_command(SimpleNamespace(provider=provider, target=credential))
    except SystemExit as exit_:
        raise ProviderRefused("refresh_refused", str(exit_.code or ""), provider=provider) from None
    except Exception as exc:  # class name only, never the message
        raise ProviderRefused("refresh_failed", type(exc).__name__, provider=provider) from None
    return {"provider": provider, "credential": credential, "refreshed": True}


def _signed_in(provider: str) -> bool:
    from hermes_cli.auth import get_auth_status

    from agent_runtime.providers.credential_source import account_signed_in

    try:
        fenced = account_signed_in(provider)  # a borrowed CLI login never reads as this provider signed in
        if fenced is not None:
            return fenced
        return bool((get_auth_status(provider) or {}).get("logged_in"))
    except Exception:  # an unreadable status reads as signed out
        return False


def _remove_own_grant_files(provider: str) -> None:
    """Run upstream's own removal step for the provider's hermes-owned grant file
    (RT-ANTHROPIC-SIGN-OUT-LEAVES-THE-HERMES-GRANT-FILE).

    ``logout_command`` clears only ``auth.json``; the pool re-seeds ``hermes_pkce`` from
    ``.anthropic_oauth.json`` on the next load, so sign-out would answer still signed in.
    The file is hermes's own (``hermes setup`` / an older login), never another tool's."""
    if provider != "anthropic":
        return
    from agent.credential_sources import find_removal_step

    step = find_removal_step(provider, "hermes_pkce")
    # MUTATION: skip this call and test_sign_out_removes_the_hermes_grant_file reddens.
    try:
        step.remove_fn(provider, None)
    except Exception as exc:  # class name only, never the message
        raise ProviderRefused("signout_failed", type(exc).__name__, provider=provider) from None


def provider_signout(provider: str) -> dict:
    """Clear this provider's sign-in (``hermes auth logout``)."""
    from hermes_cli.auth_commands import auth_logout_command

    _known(provider)
    was = _signed_in(provider)
    try:
        auth_logout_command(SimpleNamespace(provider=provider))
    except SystemExit as exit_:
        raise ProviderRefused("signout_refused", str(exit_.code or ""), provider=provider) from None
    except Exception as exc:  # class name only, never the message
        raise ProviderRefused("signout_failed", type(exc).__name__, provider=provider) from None
    _remove_own_grant_files(provider)
    return {"provider": provider, "was_signed_in": was, "signed_in": _signed_in(provider),
            "env_tokens": _env_tokens_left(provider)}


def _env_files_defining(variable: str) -> list[str]:
    """The ``.env`` files under the namespace root that set ``variable``, relative to the root.

    Only the variable's NAME is matched (``VAR=`` or ``export VAR=``); no value is read out.
    """
    from hermes_constants import get_default_hermes_root, get_hermes_home

    root = get_default_hermes_root(home=get_hermes_home())
    candidates = [root / ".env"]
    profiles = root / "profiles"
    if profiles.is_dir():
        candidates += [child / ".env" for child in sorted(profiles.iterdir()) if child.is_dir()]
    found = []
    for path in candidates:
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, ValueError):
            continue
        for line in lines:
            name = line.strip().removeprefix("export ").split("=", 1)[0].strip()
            if "=" in line and name == variable:
                found.append(path.relative_to(root).as_posix())
                break
    return found


def _remove_env_token_in_home(provider: str, variable: str, home) -> None:
    """Upstream's ``env:<VAR>`` removal under one home: the ``.env`` line (and this process's
    environment), then the pool entry it seeded — what ``hermes auth remove`` does for that source."""
    from agent.credential_pool import load_pool
    from hermes_cli.config import remove_env_value, require_env_writable
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    token = set_hermes_home_override(str(home))
    try:
        require_env_writable(variable, "remove")  # a locked .env refuses instead of reading as done
        remove_env_value(variable)
        pool = load_pool(provider)
        for index, entry in enumerate(pool.entries(), start=1):
            if entry.source == f"env:{variable}":
                pool.remove_index(index)
                break
    finally:
        reset_hermes_home_override(token)


def provider_env_token_remove(provider: str, variable: str) -> dict:
    """Delete a stale env token's ``VAR=`` lines from every ``.env`` under the namespace root
    (RT-SIGNOUT-ENV-TOKEN-REMOVE) and drop the ``env:VAR`` pool entry each seeded.

    Only a variable sign-out reported (an ``env:*`` entry still in this provider's pool) may
    be removed, so the verb cannot erase an arbitrary setting. Answers file names, never a value.
    """
    from hermes_constants import get_default_hermes_root, get_hermes_home

    _known(provider)
    left = {row["variable"]: row["files"] for row in _env_tokens_left(provider)}
    if variable not in left:
        raise ProviderRefused("env_token_unknown", provider=provider, variable=variable)
    root = get_default_hermes_root(home=get_hermes_home())
    removed = []
    for relative in left[variable]:
        try:
            _remove_env_token_in_home(provider, variable, (root / relative).parent)
        except Exception as exc:  # class name only, never the message
            raise ProviderRefused("env_token_remove_failed", type(exc).__name__, provider=provider,
                                  variable=variable, removed_from=removed) from None
        removed.append(relative)
    return {"provider": provider, "variable": variable, "removed_from": removed,
            "signed_in": _signed_in(provider), "env_tokens": _env_tokens_left(provider)}


def _env_tokens_left(provider: str) -> list[dict]:
    """``[{variable, files}]`` — the env tokens sign-out cannot clear (RT-CONNECTIONS-SHOWS-EXPIRED-LOGIN-CONNECTED).

    ``hermes auth logout`` clears stored logins; a ``.env`` line re-seeds the pool on the
    next load, so the answer names where each one lives instead of calling it a sign-in.
    A failure answers ``[]``: it never turns a done sign-out into a refusal.
    """
    try:
        from agent.credential_pool import load_pool

        variables = sorted({entry.source.removeprefix("env:") for entry in load_pool(provider).entries()
                            if str(entry.source or "").startswith("env:")})
        return [{"variable": variable, "files": _env_files_defining(variable)} for variable in variables]
    except Exception:
        return []


#: ``runtime.provider.configure``'s writes, in order, on the bound provider home's ``config.yaml``.
#: ``model.auth_mode`` and ``model.base_url`` are read only while ``model.provider`` names that
#: provider (``hermes_cli/runtime_provider_backends.py``), so the write selects it too: a mode
#: written beside another provider would be a setting nothing reads.
CONFIGURE_KEYS = ("model.provider", "model.auth_mode", "model.base_url")


def _configure_home():
    from hermes_constants import get_hermes_home

    from agent_runtime.providers.credentials import bound_provider_home

    return bound_provider_home() or get_hermes_home().resolve()


def provider_configure(provider: str, auth_mode: str, base_url: str | None = None) -> dict:
    """Write ``model.auth_mode`` (and ``model.base_url``) for a multi-mode provider (RULED 2026-10-22).

    Only a provider ``PROVIDER_AUTH_MODES`` declares, and only one of its declared modes. No secret is
    taken: a mode that ``needs_key`` is configured here and keyed through ``auth set-key``. One key at a
    time through the round-trip YAML writer, so comments and every other key survive.
    """
    from agent_runtime.providers.login_catalog import PROVIDER_AUTH_MODES
    from utils import atomic_roundtrip_yaml_update

    modes = {mode: needs_key for mode, _label, needs_key in PROVIDER_AUTH_MODES.get(provider, ())}
    if not modes:
        raise ProviderRefused("auth_mode_unsupported", provider=provider)
    if auth_mode not in modes:
        raise ProviderRefused("auth_mode_unknown", provider=provider, auth_modes=sorted(modes))
    url = (base_url or "").strip().rstrip("/") or None
    if url is not None and not url.lower().startswith(("https://", "http://")):
        raise ProviderRefused("base_url_invalid", provider=provider)
    home = _configure_home()
    path = home / "config.yaml"
    values = {"model.provider": provider, "model.auth_mode": auth_mode}
    if url is not None:
        values["model.base_url"] = url
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("", encoding="utf-8")
        for key in CONFIGURE_KEYS:
            if key in values:
                atomic_roundtrip_yaml_update(path, key, values[key])
    except Exception as exc:  # class name only
        raise ProviderRefused("configure_failed", type(exc).__name__, provider=provider) from None
    return {"provider": provider, "auth_mode": auth_mode, "base_url": url, "needs_key": modes[auth_mode],
            "written": [key for key in CONFIGURE_KEYS if key in values]}


def provider_source_set(provider: str, source: str) -> dict:
    """Choose which STORED credential a provider's turns spend (``providers.<id>.credential_source``).

    Only a provider ``PROVIDER_CREDENTIAL_SOURCES`` declares, only a declared source, and only one
    with a credential stored — a choice of nothing would bench the family that works. Written on
    the bound provider home's ``config.yaml`` (where the credentials it chooses between live)
    through the round-trip YAML writer; selects nothing else (not ``model.provider``: that is
    :func:`provider_configure`). The answer is the fact the client re-reads, never a secret.
    """
    from utils import atomic_roundtrip_yaml_update

    from agent_runtime.providers.credential_source import credential_source_block, credential_source_ids, present_credential_sources

    ids = [source_id for source_id, _label in credential_source_ids(provider)]
    if not ids:
        raise ProviderRefused("source_unsupported", provider=provider)
    if source not in ids:
        raise ProviderRefused("source_unknown", provider=provider, sources=ids)
    try:
        stored = present_credential_sources(provider).get(source)
    except Exception as exc:  # class name only
        raise ProviderRefused("source_failed", type(exc).__name__, provider=provider) from None
    if not stored:
        raise ProviderRefused("source_absent", provider=provider, source=source)
    path = _configure_home() / "config.yaml"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("", encoding="utf-8")
        atomic_roundtrip_yaml_update(path, f"providers.{provider}.credential_source", source)
        block = credential_source_block(provider) or {}
    except Exception as exc:  # class name only
        raise ProviderRefused("source_failed", type(exc).__name__, provider=provider) from None
    return {"provider": provider, "source": source, "effective": block.get("effective"),
            "sources": block.get("sources", [])}


def save_provider_key(provider: str, key: str, *, label: str | None = None, requested_by: str) -> dict:
    """Save *provider*'s API key in this home through the one credential choke point
    (``auth_noninteractive.set_key``), then give an install that names no default model the
    provider's recommended one. Answers ``{provider, label, key_var, home, credential_source}`` (the
    source block after ``set_key`` recorded a first paste's choice, null off the table); a refusal is a
    :class:`ProviderRefused` carrying ``set_key``'s code only (its text names the provider)."""
    from agent_runtime.providers.auth_noninteractive import NonInteractiveAuthError, set_key
    from agent_runtime.providers.default_model import seed_default_model_after_signin

    try:
        ack = set_key(provider, key, label=label)
    except NonInteractiveAuthError as refused:
        raise ProviderRefused(refused.code, f"{requested_by} refused: {refused.code}") from None
    seed_default_model_after_signin(ack.get("provider") or provider, requested_by=requested_by)
    return {field: ack.get(field) for field in ("provider", "label", "key_var", "home", "credential_source")}


def models_dev_entries(catalog_ids: list[str]) -> dict:
    """The models.dev entry of each asked catalog id, from upstream's registry read (memory, disk
    cache, network; called, not edited). An id the registry lacks is absent; only asked ids answer."""
    from agent.models_dev import fetch_models_dev

    registry = fetch_models_dev() or {}
    return {cid: registry[cid] for cid in dict.fromkeys(catalog_ids) if isinstance(registry.get(cid), dict)}
