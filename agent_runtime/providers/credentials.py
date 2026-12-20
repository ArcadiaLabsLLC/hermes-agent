"""Provider-only reads from an explicitly bound credential owner.

Profile config, tools and memory keep their own home. No credential is copied. Upstream's
credential readers and writers reach these through the providers door (``provider_secret``,
``provider_credential_file``, ``authentication_owner_stamps``); unbound, each answers as if
no owner existed (None, the profile's own file).
"""
from __future__ import annotations

from pathlib import Path

from agent_runtime.install_roots import get_hermes_auth_home

__layer__ = "stores"


def bound_provider_home() -> Path | None:
    home = get_hermes_auth_home()
    return Path(home).expanduser().resolve() if home else None


def provider_secret(key: str) -> str | None:
    """The bound owner's value for *key*: None means unbound; empty is an authoritative miss
    (a bound home must not borrow a profile's key). Errors propagate."""
    home = bound_provider_home()
    if home is None:
        return None
    from agent.secret_scope import build_profile_secret_scope
    from hermes_cli.env_loader import hydrate_profile_secret_sources

    hydrate_profile_secret_sources(home)
    return (build_profile_secret_scope(home).get(key) or "").strip()


def bound_provider_config() -> dict | None:
    """The bound owner's ``config.yaml``, parsed once per file signature; None when unbound,
    ``{}`` when absent or broken. Its ``providers`` block is the bound home's credential choice."""
    home = bound_provider_home()
    if home is None:
        return None
    from utils import load_yaml_file_readonly

    try:
        data = load_yaml_file_readonly(home / "config.yaml")
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def provider_credential_file(name: str, profile_home: Path) -> Path:
    """The file upstream's native credential readers AND writers use: the bound owner's, else the profile's."""
    return (bound_provider_home() or profile_home) / name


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
