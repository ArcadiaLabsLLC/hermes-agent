"""Anthropic's two credential families: which a pooled row is, which is stored, and what a turn spends.

The provider-generic choice (``providers.<id>.credential_source``, the bench, the borrowed-login
fence) is :mod:`agent_runtime.providers.credential_source`; this module is the one provider
that declares a choice. Its family reader answers ``account`` or ``api_key`` for a pool row,
which families are stored, and what upstream's ladder spends when no choice is set; its
resolver is the token an explicit choice spends (``agent/anthropic_credentials.py`` asks it
through the providers door before its own ladder). No credential value leaves the facts: the
block answers ids, labels and booleans; only the resolver and the usage read hand a token on.

Fenced (a process Eternia spawned, ``credential_source.borrowed_login_fenced``) the account half
is the Hermes PKCE grant, an env token or a manual row, never Claude Code's own login
(``RT-ANTHROPIC-ACCOUNT-NEVER-BORROWS-CLAUDE-CODE-LOGIN``).
"""

from __future__ import annotations

from typing import Any, Optional

from agent_runtime.providers.credential_source import ACCOUNT, API_KEY, borrowed_login_fenced, has_secret

__layer__ = "stores"

__all__ = [
    "account_usage_token",
    "entry_family",
    "ladder_source",
    "present_sources",
    "resolve_chosen_anthropic_token",
]

#: Pool sources whose family is not read from ``auth_type``: an env token in
#: ``ANTHROPIC_TOKEN`` that is not ``sk-ant-oat`` shaped still IS an account token.
_SOURCE_FAMILY = {
    "env:ANTHROPIC_TOKEN": ACCOUNT,
    "env:CLAUDE_CODE_OAUTH_TOKEN": ACCOUNT,
    "hermes_pkce": ACCOUNT,
    "claude_code": ACCOUNT,
    "env:ANTHROPIC_API_KEY": API_KEY,
}

_ACCOUNT_ENV = ("ANTHROPIC_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


def _env(*names: str) -> str:
    from agent_runtime._upstream_doors import anthropic_env

    return anthropic_env(*names)


def entry_family(entry: Any) -> str:
    """``account`` or ``api_key`` for one pooled Anthropic row."""
    source = str(getattr(entry, "source", "") or "")
    if source in _SOURCE_FAMILY:
        return _SOURCE_FAMILY[source]
    from agent.credential_pool import AUTH_TYPE_OAUTH

    return ACCOUNT if getattr(entry, "auth_type", None) == AUTH_TYPE_OAUTH else API_KEY


# ── what a turn spends ───────────────────────────────────────────────────────


def _account_token() -> Optional[str]:
    """The ladder's account half, in the ladder's order: env OAuth token, pool grant, borrowed login."""
    import functools

    from agent import anthropic_credentials as creds

    from agent_runtime import _upstream_doors as doors

    token = _env(*_ACCOUNT_ENV)
    if borrowed_login_fenced():  # never the borrowed login, not even to swap a static env token for it
        return token or doors.anthropic_pool_account_token()
    read = functools.cache(creds.read_claude_code_credentials)
    if token:
        return doors.anthropic_prefer_refreshable_token(token, read()) or token
    return doors.anthropic_pool_account_token() or doors.anthropic_resolve_claude_code_token(read())


def resolve_chosen_anthropic_token(model: Optional[str] = None) -> Optional[str]:
    """The token an explicit choice spends; None when unset (the caller's ladder runs).

    ``""`` means "chosen, and nothing usable": the chosen token benched for *model* does NOT
    fall to the other family. Only a family with nothing stored falls through.

    Fenced it never answers None: unset runs the ladder's order here, without the borrowed
    login, so upstream's ladder never reaches it."""
    from agent_runtime import _upstream_doors as doors
    from agent_runtime.providers.credential_source import chosen_credential_source

    chosen = chosen_credential_source("anthropic")
    if chosen is None:
        if not borrowed_login_fenced():
            return None
        token = _env(*_ACCOUNT_ENV) or _env("ANTHROPIC_API_KEY") or doors.anthropic_pool_account_token()
        return doors.anthropic_token_unless_benched(token, model) or ""

    api_key = _env("ANTHROPIC_API_KEY")
    if chosen == API_KEY and api_key:
        return doors.anthropic_token_unless_benched(api_key, model) or ""
    account = _account_token()
    if account:
        return doors.anthropic_token_unless_benched(account, model) or ""
    return doors.anthropic_token_unless_benched(api_key, model) or ""


# ── what is stored ───────────────────────────────────────────────────────────


def _stored_account_token() -> Optional[str]:
    """The account's stored token, read where it is stored: env, the Hermes PKCE file, then the
    borrowed Claude Code login when adoption is on and the fence is down. No refresh, no lease."""
    from agent import anthropic_credentials as creds
    from agent.credential_sources import adopt_external_logins_enabled

    token = _env(*_ACCOUNT_ENV) or (creds.read_hermes_oauth_credentials() or {}).get("accessToken")
    if not token and not borrowed_login_fenced() and adopt_external_logins_enabled():
        token = (creds.read_claude_code_credentials() or {}).get("accessToken")
    return str(token or "").strip() or None


def _manual_families() -> set[str]:
    from agent.credential_pool import PooledCredential, read_credential_pool

    from agent_runtime._upstream_doors import pool_source_is_manual

    families: set[str] = set()
    for payload in read_credential_pool("anthropic"):
        if not isinstance(payload, dict) or not pool_source_is_manual(str(payload.get("source") or "")):
            continue
        entry = PooledCredential.from_dict("anthropic", payload)
        if has_secret(entry):
            families.add(entry_family(entry))
    return families


def present_sources() -> dict[str, bool]:
    """``{account: stored?, api_key: stored?}``. Reads, never refreshes."""
    try:
        manual = _manual_families()
    except Exception:
        manual = set()
    return {
        ACCOUNT: _stored_account_token() is not None or ACCOUNT in manual,
        API_KEY: bool(_env("ANTHROPIC_API_KEY")) or API_KEY in manual,
    }


def ladder_source(present: dict[str, bool]) -> Optional[str]:
    """The family upstream's ladder spends with no choice set: env account token, env key, stored
    grant, then a pooled key."""
    if _env(*_ACCOUNT_ENV):
        return ACCOUNT
    if _env("ANTHROPIC_API_KEY"):
        return API_KEY
    if present.get(ACCOUNT):
        return ACCOUNT
    return API_KEY if present.get(API_KEY) else None


def account_usage_token() -> Optional[str]:
    """The Claude account's stored token for a USAGE read, with no refresh and no pool lease.

    While the API key is effective the pool benches (or, unset, prunes) the account rows, so
    the grant is read where it is stored. An expired token simply reads no windows."""
    return _stored_account_token()
