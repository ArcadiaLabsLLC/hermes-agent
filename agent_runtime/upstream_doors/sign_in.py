"""Provider sign-ins: upstream's Codex, xAI, MiniMax and Nous OAuth flows (each already takes ``open_browser`` / ``on_verification`` / ``on_expiry``; only its name is private) and the auth store paths and write they share. ``providers.browser_login`` drives them.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-PROVIDER-SIGN-IN-FLOWS-ARE-PUBLIC``
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

__layer__ = "models"
__all__ = [
    "auth_file_path",
    "auth_persist_provider_state",
    "auth_store_lock",
    "auth_store_paths",
    "codex_browser_login",
    "codex_device_code_login",
    "codex_save_tokens",
    "is_this_computers_google_sign_in",
    "minimax_oauth_login",
    "nous_device_code_login",
    "nous_sync_pool_from_auth_store",
    "xai_device_code_login",
]


def auth_store_paths() -> tuple[Path, ...]:
    """The auth stores provider resolution reads: the profile's ``auth.json`` (``_auth_file_path``),
    then the shared root's (``_global_auth_file_path``) when there is one."""
    from hermes_cli.auth import _auth_file_path, _global_auth_file_path

    shared = _global_auth_file_path()
    return (_auth_file_path(),) if shared is None else (_auth_file_path(), shared)


def auth_persist_provider_state(provider_id: str, state: dict, *, set_active: bool) -> None:
    """Save a fresh login to the selected auth store (``_persist_provider_state_to_store`` at
    ``_auth_file_path()``), choosing the inference provider only when *set_active*."""
    from hermes_cli.auth import _auth_file_path, _persist_provider_state_to_store

    _persist_provider_state_to_store(provider_id, state, _auth_file_path(), set_active=set_active)


def codex_device_code_login(**kwargs) -> dict:
    """``hermes_cli.auth_codex._codex_device_code_login``."""
    from hermes_cli.auth_codex import _codex_device_code_login

    return _codex_device_code_login(**kwargs)


def codex_browser_login(**kwargs) -> dict:
    """``hermes_cli.auth_codex_browser._codex_browser_login``."""
    from hermes_cli.auth_codex_browser import _codex_browser_login

    return _codex_browser_login(**kwargs)


def codex_save_tokens(tokens, **kwargs) -> None:
    """``hermes_cli.auth_codex._save_codex_tokens``."""
    from hermes_cli.auth_codex import _save_codex_tokens

    _save_codex_tokens(tokens, **kwargs)


def xai_device_code_login(**kwargs) -> dict:
    """``hermes_cli.auth_xai._xai_oauth_device_code_login``."""
    from hermes_cli.auth_xai import _xai_oauth_device_code_login

    return _xai_oauth_device_code_login(**kwargs)


def minimax_oauth_login(**kwargs) -> dict:
    """``hermes_cli.auth_minimax._minimax_oauth_login``."""
    from hermes_cli.auth_minimax import _minimax_oauth_login

    return _minimax_oauth_login(**kwargs)


def is_this_computers_google_sign_in(key: Any) -> bool:
    """Whether *key* is Vertex' token of whoever is signed in to Google on this computer, or what fetches it, and not that of
    an agent's own service account (``agent.vertex_adapter``)."""
    if "agent.vertex_adapter" not in sys.modules:
        return False  # nobody fetched one yet
    from agent.vertex_adapter import _creds_cache, _resolve_credentials_path, _sa_snapshot, vertex_access_token

    if key is vertex_access_token:
        return _resolve_credentials_path(None) is None
    held = _creds_cache.get(_sa_snapshot(None)[1])
    return bool(held) and key == held[0].token


def nous_device_code_login(**kwargs) -> dict:
    """``hermes_cli.auth_nous._nous_device_code_login``."""
    from hermes_cli.auth_nous import _nous_device_code_login

    return _nous_device_code_login(**kwargs)


def nous_sync_pool_from_auth_store() -> None:
    """``hermes_cli.auth_nous._sync_nous_pool_from_auth_store``: the Nous pool row follows a new grant."""
    from hermes_cli.auth_nous import _sync_nous_pool_from_auth_store

    _sync_nous_pool_from_auth_store()


def auth_file_path() -> Path:
    """``hermes_cli.auth._auth_file_path()``: the active profile's ``auth.json``, with upstream's pytest seat belt
    (a test that forgot to sandbox ``HERMES_HOME`` cannot reach the real root). Read by ``providers.auth_extensions``
    for the rotation sidecar beside it."""
    from hermes_cli import auth

    return auth._auth_file_path()


def auth_store_lock():
    """``hermes_cli.auth._auth_store_lock()``: the auth store's lock, so a fork write beside it (the rotation state)
    serializes with credential writes under the existing lock order."""
    from hermes_cli import auth

    return auth._auth_store_lock()
