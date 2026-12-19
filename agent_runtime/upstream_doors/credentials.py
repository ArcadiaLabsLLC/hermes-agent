"""Credentials and their health: the rungs of upstream's Anthropic token ladder, the account usage fetchers, the auth store read, pool sources, Codex claims, and the status labels and retry window ``hermes auth list`` and ``hermes status`` show. Nothing here decides; each door is the upstream function.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-PROVIDER-STATUS-READS-ARE-PUBLIC``
- ``FH-UP-CREDENTIALS-PUBLISH-THE-ANTHROPIC-LADDER-AND-ACCOUNT-USAGE``
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

__layer__ = "models"
__all__ = [
    "account_identity_id",
    "anthropic_account_usage",
    "anthropic_env",
    "anthropic_oauth_file",
    "anthropic_pool_account_token",
    "anthropic_prefer_refreshable_token",
    "anthropic_resolve_claude_code_token",
    "anthropic_token_unless_benched",
    "classify_exhausted_status",
    "codex_access_token_is_expiring",
    "codex_account_claims",
    "codex_account_usage",
    "configured_model_label",
    "display_source",
    "effective_provider_label",
    "exhausted_until",
    "first_env_value",
    "format_exhausted_status",
    "load_auth_store",
    "normalize_provider",
    "openrouter_account_usage",
    "pool_codex_credential",
    "pool_source_is_manual",
    "provider_base_url",
    "read_codex_tokens",
    "status_api_keys",
]


def anthropic_env(*names: str) -> str:
    """First non-blank profile-scoped env value among *names* (``_first_env``)."""
    from agent.anthropic_credentials import _first_env

    return _first_env(*names)


def anthropic_token_unless_benched(token, model):
    """*token* unless the pool benched it for *model* (``_available_anthropic_token``)."""
    from agent.anthropic_credentials import _available_anthropic_token

    return _available_anthropic_token(token, model)


def anthropic_prefer_refreshable_token(env_token: str, creds):
    """A refreshable Claude Code token over a static env one (``_prefer_refreshable_claude_code_token``), read
    with the refreshing resolver upstream's own runtime ladder (``resolve_anthropic_token``) hands it."""
    from agent.anthropic_credentials import (
        _prefer_refreshable_claude_code_token,
        _resolve_claude_code_token_from_credentials,
    )

    return _prefer_refreshable_claude_code_token(env_token, creds, _resolve_claude_code_token_from_credentials)


def anthropic_pool_account_token():
    """The pool's first Hermes-owned OAuth grant, read-only (``_resolve_anthropic_pool_token``)."""
    from agent.anthropic_credentials import _resolve_anthropic_pool_token

    return _resolve_anthropic_pool_token(skip_borrowed=True)


def anthropic_resolve_claude_code_token(creds):
    """The borrowed Claude Code login's token (``_resolve_claude_code_token_from_credentials``)."""
    from agent.anthropic_credentials import _resolve_claude_code_token_from_credentials

    return _resolve_claude_code_token_from_credentials(creds)


def anthropic_oauth_file() -> Path:
    """The Hermes PKCE grant file (``_get_hermes_oauth_file``)."""
    from agent.anthropic_credentials import _get_hermes_oauth_file

    return _get_hermes_oauth_file()


def account_identity_id(provider: str, entry: Any) -> str:
    """The stable non-secret account id of one pool entry (``_identity_id_for``): the ``accounts[].id`` the
    picker's ``usage`` rows carry, so a chat's billed lane joins them by that id and never mints its own."""
    from agent.account_usage_cache import _identity_id_for

    return _identity_id_for(provider, entry)


def anthropic_account_usage(api_key: Optional[str] = None):
    """The Account's ``/api/oauth/usage`` read (``_fetch_anthropic_account_usage``), with *api_key* or the
    resolved credential, called DIRECTLY: ``fetch_account_usage`` writes the picker's cache (the plan half
    of an API-key lane must not become the picker's Anthropic gauge) and its blanket ``except`` erases the
    failure class the usage lanes report (``agent_runtime/providers/usage_lanes/fetch.usage_answer``)."""
    from agent.account_usage import _fetch_anthropic_account_usage

    return _fetch_anthropic_account_usage(api_key=api_key)


def codex_account_usage():
    """``agent.account_usage._fetch_codex_account_usage``, called directly (as :func:`anthropic_account_usage`)."""
    from agent.account_usage import _fetch_codex_account_usage

    return _fetch_codex_account_usage()


def openrouter_account_usage(base_url: Optional[str], api_key: Optional[str]):
    """``agent.account_usage._fetch_openrouter_account_usage``, called directly (as :func:`anthropic_account_usage`)."""
    from agent.account_usage import _fetch_openrouter_account_usage

    return _fetch_openrouter_account_usage(base_url, api_key)


def load_auth_store(auth_file: Any) -> dict:
    """``hermes_cli.auth._load_auth_store``: the parsed ``auth.json`` at ``auth_file`` (``{}`` when absent), read by
    ``persona_seed_defaults`` for the credential pool a new persona may seed from."""
    from hermes_cli.auth import _load_auth_store

    return _load_auth_store(auth_file)


def pool_source_is_manual(source: str) -> bool:
    """A ``manual`` / ``manual:*`` pool row (``credential_pool._is_manual_source``)."""
    from agent.credential_pool import _is_manual_source

    return _is_manual_source(source)


def codex_account_claims(token, identity: str) -> dict:
    """Existing JWT decoder, only for the credential whose usage was reported.

    Two named private-import exceptions (owner ruling 2026-10-15). Door wanted:
    the "Public Codex credential claims door" request in the upstream footprint
    ledger."""
    from agent.account_usage import _codex_snapshot_identity
    from hermes_cli.auth_constants import _decode_jwt_claims

    if not isinstance(token, str) or _codex_snapshot_identity(token) != identity:
        return {}
    return _decode_jwt_claims(token)


def exhausted_until(entry: Any, *, sole_credential: bool = False) -> Optional[float]:
    """``agent.credential_pool._exhausted_until``: when an exhausted credential retries.

    ``sole_credential`` is the pool's own sole-row TTL switch; ``agent_runtime.providers.auth_extensions``
    passes it so its Codex pool-row refusal reads the selection rule through this door too.
    """
    from agent.credential_pool import _exhausted_until

    return _exhausted_until(entry, sole_credential=sole_credential)


def classify_exhausted_status(entry: Any) -> tuple[str, bool]:
    """``hermes_cli.auth_commands._classify_exhausted_status``: ``(label, retryable)``."""
    from hermes_cli.auth_commands import _classify_exhausted_status

    return _classify_exhausted_status(entry)


def format_exhausted_status(entry: Any) -> str:
    """``hermes_cli.auth_commands._format_exhausted_status``: the human status suffix."""
    from hermes_cli.auth_commands import _format_exhausted_status

    return _format_exhausted_status(entry)


def display_source(source: str) -> str:
    """``hermes_cli.auth_commands._display_source``: a credential source as `auth list` shows it."""
    from hermes_cli.auth_commands import _display_source

    return _display_source(source)


def configured_model_label(config: dict) -> str:
    """``hermes_cli.status._configured_model_label``."""
    from hermes_cli.status import _configured_model_label

    return _configured_model_label(config)


def effective_provider_label() -> str:
    """``hermes_cli.status._effective_provider_label``."""
    from hermes_cli.status import _effective_provider_label

    return _effective_provider_label()


def first_env_value(names: Any) -> str:
    """``hermes_cli.status._first_env_value``: the first set env var of ``names``."""
    from hermes_cli.status import _first_env_value

    return _first_env_value(names)


def status_api_keys() -> dict:
    """``hermes_cli.status_auth._API_KEYS``: the status box's API-key registry, in its order."""
    from hermes_cli.status_auth import _API_KEYS

    return _API_KEYS


def read_codex_tokens() -> dict:
    """``hermes_cli.auth_codex._read_codex_tokens()``: the Codex singleton's stored tokens, read only; raises
    ``AuthError`` when there are none."""
    from hermes_cli import auth_codex

    return auth_codex._read_codex_tokens()


def pool_codex_credential() -> tuple[str, str]:
    """``hermes_cli.auth_codex._pool_codex_credential()``: the pooled Codex ``(access_token, account)``."""
    from hermes_cli import auth_codex

    return auth_codex._pool_codex_credential()


def codex_access_token_is_expiring(token: Any, skew_seconds: int) -> bool:
    """``hermes_cli.auth_codex._codex_access_token_is_expiring``: the token expires within ``skew_seconds``."""
    from hermes_cli import auth_codex

    return auth_codex._codex_access_token_is_expiring(token, skew_seconds)


def normalize_provider(provider: str) -> str:
    """``hermes_cli.auth_commands._normalize_provider``: ``hermes auth``'s provider id for a name or alias."""
    from hermes_cli import auth_commands

    return auth_commands._normalize_provider(provider)


def provider_base_url(provider: str) -> str:
    """``hermes_cli.auth_commands._provider_base_url``: the base URL ``hermes auth add`` stores with a provider's key."""
    from hermes_cli import auth_commands

    return auth_commands._provider_base_url(provider)
