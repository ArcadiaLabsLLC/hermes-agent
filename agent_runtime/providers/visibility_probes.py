"""The per-probe reads of the provider list: the status box's model and provider, its API-key rows and the OAuth logins."""

from __future__ import annotations

import logging

from agent_runtime.upstream_doors import configured_model_label, effective_provider_label, first_env_value, status_api_keys

from .credential_health import refused_tokens, token_digest

__layer__ = "stores"
__all__ = [
    "provider_visibility_api_keys",
    "provider_visibility_auth_logins",
    "provider_visibility_environment",
]

logger = logging.getLogger(__name__)


def provider_visibility_environment() -> dict:
    try:
        from hermes_cli.config import load_config

        config = load_config()
    except Exception:
        config = {}
    return {
        "model": configured_model_label(config),
        "provider": effective_provider_label(),
    }


def provider_visibility_api_keys() -> list[dict]:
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
    digest = token_digest(key)
    if digest is None:
        return False
    try:
        return digest in refused_tokens("anthropic")
    except Exception:
        logger.warning("provider_token_fold_failed provider=anthropic", exc_info=True)
        return False


def provider_visibility_auth_logins() -> list[dict]:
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
