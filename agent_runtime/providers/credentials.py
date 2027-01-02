"""Provider-only reads from an explicitly bound credential owner.

Profile config, tools and memory keep their own home. No credential is copied. Upstream's
credential readers and writers reach these through the providers door (``provider_secret``,
``provider_credential_file``, ``authentication_owner_stamps``); unbound, each answers as if
no owner existed (None, the profile's own file).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.providers.homes import (
    bound_home as bound_provider_home, connections_home, ended_in, own_serve_home, secret_homes, shared_definitions, shared_homes, stands_in)
from agent_runtime.providers.homes import _provider_name as provider_name
from agent_runtime.providers.key_addresses import provider_kept, variable_kept
from agent_runtime.vocabulary import read_once

__layer__ = "stores"


def provider_secret(key: str) -> str | None:
    """The value of *key* in the home of the provider it belongs to (``homes.home_of``): None means unbound; empty is an
    authoritative miss (a bound home must not borrow a profile's key). Errors propagate."""
    home = bound_provider_home()
    if home is None:
        return None
    from hermes_constants import get_hermes_home

    return read_once(("provider secret", home, get_hermes_home(), key), lambda: _secret_in(home, key))


def _secret_in(home: Path, key: str) -> str:
    from agent.secret_scope import build_profile_secret_scope
    from hermes_cli.env_loader import hydrate_profile_secret_sources
    from hermes_constants import get_hermes_home

    if variable_kept(key):
        return (build_profile_secret_scope(get_hermes_home()).get(key) or "").strip()

    shared = shared_homes()
    for asked in secret_homes(shared, key) if shared else (home,):
        hydrate_profile_secret_sources(asked)
        if value := (build_profile_secret_scope(asked).get(stands_in(key) if shared else key) or "").strip():
            return value
    return ""


def bound_provider_config() -> dict | None:
    """The bound owner's ``config.yaml``, parsed once per file signature; None when unbound,
    ``{}`` when absent or broken. Its ``providers`` block is the bound home's credential choice."""
    home = bound_provider_home()
    if home is None:
        return None
    if shared := shared_homes():
        return shared_definitions(shared, {held.path: held.config for held in shared.homes})
    from utils import load_yaml_file_readonly

    try:
        data = load_yaml_file_readonly(home / "config.yaml")
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def provider_credential_file(name: str, profile_home: Path) -> Path:
    """The file upstream's native credential readers AND writers use: the bound owner's, else the profile's. Of an
    install's two homes ``auth.json`` is Connections', with the account folder's behind it for each provider
    (``provider_root_credential_file``); Claude's file is whichever home answers for it."""
    if name == ".anthropic_oauth.json" and provider_kept("anthropic"):
        from hermes_constants import get_hermes_home

        return get_hermes_home() / name  # its own, where there is one
    if name == ".anthropic_oauth.json" and bound_provider_home() is None and _is_in_the_account_alone(name, profile_home):
        return profile_home.parent.parent / name
    if shared := shared_homes():
        return (shared.home_of("anthropic") if name == ".anthropic_oauth.json" else shared.homes[0].path) / name
    return (bound_provider_home() or profile_home) / name


def _is_in_the_account_alone(name: str, profile_home: Path) -> bool:
    """Whether Eternia's own serve finds *name* in the account folder and not in its home. It is only written where it was
    read: a renewal, never a new sign-in."""
    from agent_runtime.secret_files import secret_files

    root = profile_home.resolve().parent.parent
    return connections_home(root) == profile_home.resolve() and not secret_files.view(profile_home / name).exists() and (
        secret_files.view(root / name).exists())


def provider_root_credential_file(name: str, root: Path) -> Path:
    """The file upstream's readers fall back to for a provider, and renew a sign-in they found there in: the account
    folder's behind Connections', else the bound owner's own, which upstream takes for "there is no other"."""
    return root / name if shared_homes() else provider_credential_file(name, root)


def account_sign_ins(store: dict) -> dict:
    """*store*, the account folder's auth.json, without the providers that Connections answers for. Its own list shows what
    is there, until it was ended in Connections."""
    if shared := shared_homes():
        def answers(name: str) -> bool:
            return shared.home_of(name) == shared.homes[1].path
    elif (home := own_serve_home()) and (ended := ended_in(home)):
        # MUTATION: answer ``store`` and Connections still shows the sign-in that was ended there.
        def answers(name: str) -> bool:
            return provider_name(name) not in ended
    else:
        return store
    # MUTATION: answer ``store`` and test_what_is_removed_in_connections's sign-in comes back.
    return {**store, **{section: {name: rows for name, rows in store[section].items() if answers(name)}
                        for section in ("providers", "credential_pool") if isinstance(store.get(section), dict)}}


def claude_file_row(pool: Any, entry: Any, borrowed_from: Path | None) -> Any:
    """*entry*, when it is the pool's row for Claude's file, with what the file holds now (``CredentialPool._adopt``); the
    same object when that is what it has, and for any other row. The file is the one its renewal is written to:
    *borrowed_from*, the root's, for a row that a profile borrows."""
    if entry.source != "hermes_pkce":
        return entry
    from agent_runtime.secret_files import secret_files
    from agent_runtime.upstream_doors import anthropic_oauth_file

    held = secret_files.read_json_or_empty(borrowed_from or anthropic_oauth_file())
    if not (held.get("accessToken") and held.get("refreshToken")) or held["refreshToken"] == entry.refresh_token:
        return entry
    # A renewal writes the file first (``_commit_anthropic_rotation``), so it is never behind; should it be, the row stays.
    # MUTATION: leave this out and test_claudes_file_is_taken_when_it_is_the_newer_one puts a spent pair back.
    if (held.get("expiresAt") or 0) < (entry.expires_at_ms or 0):
        return entry
    no_error = {name: None for name in vars(entry) if name.startswith(("last_status", "last_error"))}
    return pool._adopt(entry, access_token=held["accessToken"], refresh_token=held["refreshToken"],
                       expires_at_ms=held.get("expiresAt") or entry.expires_at_ms, **no_error)


def not_older_than_their_rows(sources: list[tuple[str, Any]], rows: list) -> list[tuple[str, Any]]:
    """*sources*, the ``(name, pair)`` a pool is filled from. In place of Claude's file, the pair its row in *rows* has when that
    one is good for longer: the file was left behind, and its pair is spent. With one date the file's, which a renewal writes first."""
    row = next((row for row in rows if row.source == "hermes_pkce" and row.access_token and row.refresh_token and row.expires_at_ms), None)

    # MUTATION: answer ``pair`` and test_claudes_file_left_behind_is_not_taken sends the spent one.
    def newest(name: str, pair: Any) -> Any:
        if name != "hermes_pkce" or row is None or not pair or not 0 < (pair.get("expiresAt") or 0) < row.expires_at_ms:
            return pair
        return {**pair, "accessToken": row.access_token, "refreshToken": row.refresh_token, "expiresAt": row.expires_at_ms}
    return [(name, newest(name, pair)) for name, pair in sources]


def owns_credential_home() -> bool:
    """Source cleanup resolves .env and grant files under the serve's own home."""
    from hermes_constants import get_hermes_home

    owner = bound_provider_home()
    return owner is None or owner == get_hermes_home().resolve()


def owned_pools() -> dict:
    """Only the active store, excluding credentials a profile can merely read from the root."""
    from agent_runtime.upstream_doors import auth_file_path, load_auth_store

    return load_auth_store(auth_file_path()).get("credential_pool") or {}


def credential_write_refusal(pools: dict, provider: str, credential: str, *, removing: bool) -> str | None:
    """Source cleanup must never reach a different owner or a sibling pool."""
    from hermes_cli.config import env_write_refusal

    matches = [row for row in pools.get(provider, ()) if row.get("id") == credential]
    if not matches:
        return "credential_scope_mismatch"
    if not credential or len(matches) != 1:
        return "credential_ambiguous"
    source = matches[0].get("source", "")
    if removing and source.startswith("env:"):
        if any(row.get("source") == source for other, rows in pools.items() if other != provider for row in rows):
            return "credential_shared"
        if env_write_refusal(source.removeprefix("env:"), "remove"):
            return "credential_locked"
    return None


def authentication_owner_stamps() -> tuple:
    """Revision identities of the auth stores provider resolution reads (the profile's and the
    shared one). No credential is read; creation, rotation, replacement and sign-out all change
    the identity, so a caller memoising on it needs no separate auth-path cascade."""
    from agent_runtime.upstream_doors import auth_store_paths

    stamps = []
    for path in auth_store_paths():
        try:
            stat = path.stat()
            stamps.append((str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino))
        except FileNotFoundError:
            stamps.append((str(path), None, None, None))
    return tuple(stamps)


def provider_config_home():
    """The provider home a configure or a credential-source choice writes ``config.yaml`` in: the bound provider
    home, else this profile's."""
    from hermes_constants import get_hermes_home

    return bound_provider_home() or get_hermes_home().resolve()
