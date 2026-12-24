"""Which of an install's two homes a provider is resolved in.

Eternia's Connections saves in its serve's profile (``profiles/base``); older sign-ins and keys may be in the account
folder, the root that profile lies in. A provider is resolved whole in ONE of them (:meth:`_Shared.home_of`): address, key,
sign-in and switches, so a key never goes to an address it was not saved for. Nothing is copied between them.

A process that Eternia did not start, or that was told an auth home (``HERMES_AUTH_HOME``: an agent's terminal, a QA
pool), has the home it is bound to and no other.
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, NamedTuple

from agent_runtime.install_roots import AUTH_HOME_ENV, get_hermes_auth_home, get_hermes_head_home, launcher_spawned

__layer__ = "stores"

_ADDRESS = ("base_url", "baseUrl", "url", "api")
_SECRET = ("api_key", "key_env", "api_key_env", "key_cmd")
_DEFINITIONS = ("providers", "custom_providers", "model_catalog")
_VARIABLES = {"OPENROUTER_API_KEY": "openrouter"}  # upstream's registry leaves this provider out


class _Home(NamedTuple):
    """What one home has. Names are canonical (:func:`_name`)."""

    path: Path
    config: dict
    answers: frozenset[str]  # anything saved for the provider, a removal and a switch-off included
    settled: frozenset[str]  # of those, what upstream reads from its auth.json whoever asks, and the switched off


class _Shared(NamedTuple):
    """Both homes, and what follows for the agent whose profile is asked for."""

    homes: tuple[_Home, _Home]  # Connections, the account folder
    model: Path | None  # the home whose default model it runs on; None: it has its own, or neither home has one
    fallbacks: tuple[dict, ...] | None  # the shared list, None when it has its own or neither home has one
    pinned: dict[str, Path]  # the home of each provider a default or fallback in use has an address for
    variables: dict[str, set[Path]]  # the homes whose entry in use names this variable as its key

    def home_of(self, provider: str) -> Path:
        """The home *provider* is resolved in, whole. The address of a shared default or fallback decides, then Connections
        if anything was saved, removed or switched off there, then the account folder."""
        name, (connections, account) = _name(provider), self.homes
        # MUTATION: skip the pins and test_a_key_goes_to_no_address_it_was_not_saved_for asks the account's with Connections' key.
        return self.pinned.get(name) or (connections if name in connections.answers else account).path


_HELD: ContextVar[dict | None] = ContextVar("agent_runtime_provider_homes", default=None)


@contextmanager
def provider_homes_held() -> Iterator[None]:
    """A run goes on with the homes it began with; the next one looks again."""
    token = _HELD.set({})
    try:
        yield
    finally:
        _HELD.reset(token)


def connections_home(root: Path) -> Path | None:
    """The profile of ``root`` where the Eternia that started this process saves; None when there is none."""
    if os.environ.get(AUTH_HOME_ENV, "").strip() or not launcher_spawned(os.environ):
        return None
    head = get_hermes_head_home().expanduser().resolve()
    return head if head.parent == root.resolve() / "profiles" else None


def shared_homes(own: Path | None = None) -> _Shared | None:
    """Both homes as the agent whose profile is at *own* reads them; None when there is one home. Without *own*, as the
    run on hand reads them: only one that borrows its sign-ins, as every turn does. The serve's own reads are its own."""
    from hermes_constants import get_default_hermes_root, get_hermes_home

    root = get_default_hermes_root().resolve()
    if (connections := connections_home(root)) is None or (own is None and bound_home() not in (connections, root)):
        return None
    own, held = (own or get_hermes_home()).resolve(), _HELD.get()
    if held is not None and (own, root) in held:
        return held[own, root]
    shared = _shared(_home(connections, root), _home(root), own)
    if held is not None:
        held[own, root] = shared
    return shared


def bound_home() -> Path | None:
    home = get_hermes_auth_home()
    return Path(home).expanduser().resolve() if home else None


def secret_homes(shared: _Shared, variable: str) -> tuple[Path, ...]:
    """Where *variable* may be read, the first that has it: the home of what it is the key of, both when nothing says,
    none when it is the key of two things in different homes."""
    from hermes_cli.auth import PROVIDER_REGISTRY

    plain = re.sub(r"_\d+$", "", variable)
    names = {name for name, provider in PROVIDER_REGISTRY.items()
             if plain in (*provider.api_key_env_vars, provider.base_url_env_var)} | ({_VARIABLES[plain]} if plain in _VARIABLES else set())
    found = {shared.home_of(name) for name in names} | shared.variables.get(variable, set())
    # MUTATION: answer the first of two and that test's last case sends one of them.
    return tuple(found) if len(found) == 1 else () if found else tuple(home.path for home in shared.homes)


def shared_definitions(shared: _Shared, configs: dict[Path, dict]) -> dict[str, Any]:
    """The provider definitions in the two homes' *configs*, each from its provider's home. An entry with neither address
    nor key (a timeout, a chosen source) also counts from the other one, where that home has no entry."""
    named = {path: {name for name, _entry in _entries(config)} for path, config in configs.items()}

    def ours(path: Path, name: str, entry: Any) -> bool:
        home = shared.home_of(name)
        return home == path or not (_answers(entry) or _name(name) in named[home])

    found: dict[str, Any] = {}
    for path, config in reversed(configs.items()):
        if isinstance(providers := config.get("providers"), dict):
            found["providers"] = {**found.get("providers", {}), **{k: v for k, v in providers.items() if ours(path, k, v)}}
        if isinstance(listed := config.get("custom_providers"), list):
            found["custom_providers"] = [entry for entry in listed if ours(path, _listed_name(entry), entry)] + found.get("custom_providers", [])
        if "model_catalog" in config:
            found["model_catalog"] = config["model_catalog"]
    return found


def filled_from_the_install(install: Path, shared: _Shared | None, live: dict) -> dict:
    """*live*, an agent's profile config, with the provider definitions of the install's homes (*shared*, else *install*
    alone) in place of its own, and their default model and fallback models where it names none: the ONE rule of the
    turn's checks (``provider_configuration``) and of the chat's own config (``agent_profile_config``), so what is checked
    is what is asked. A profile may hold an entry of the same name, as a copied agent's does, without its key. A read
    view: nothing is written to the profile."""
    from agent_runtime.runtime_config import configuration_at
    from hermes_cli.fallback_config import get_fallback_chain

    # MUTATION: keep the profile's entries and test_the_installs_provider_is_asked_with_the_installs_key reddens.
    filled = {key: value for key, value in live.items() if key not in _DEFINITIONS}
    configs = {path: configuration_at(path) for path in ([home.path for home in shared.homes] if shared else [install])}
    filled.update(shared_definitions(shared, configs) if shared else {k: v for k, v in configs[install].items() if k in _DEFINITIONS})
    model = shared.model if shared else install
    if not filled.get("model") and model and configs[model].get("model"):
        filled["model"] = configs[model]["model"]
    # MUTATION: skip this and test_the_installs_fallback_answers_when_the_first_model_cannot reddens.
    if not get_fallback_chain(live):
        listed = shared.fallbacks if shared else get_fallback_chain(configs[install])
        if listed is not None:
            filled.pop("fallback_model", None)
            filled["fallback_providers"] = [dict(entry) for entry in listed]
    return filled


def _name(provider: Any) -> str:
    from hermes_cli.auth import PROVIDER_REGISTRY
    from hermes_cli.models import normalize_provider
    from providers import list_providers

    name = str(provider or "").strip().lower().replace(" ", "-")
    if name.startswith("custom:") and len(name) > 7:
        return name[7:]
    if name and name not in PROVIDER_REGISTRY:
        name = next((listed.name for listed in list_providers() if name in listed.aliases), None) or normalize_provider(name)
    return known.id if (known := PROVIDER_REGISTRY.get(name)) else name


def _listed_name(entry: Any) -> str:
    return str(entry.get("name") or entry.get("base_url") or "") if isinstance(entry, dict) else ""


def _entries(config: dict) -> Iterator[tuple[str, dict]]:
    """Each provider definition of *config* under its canonical name, and under the name it is shown by."""
    providers, listed = config.get("providers"), config.get("custom_providers")
    for key, entry in providers.items() if isinstance(providers, dict) else ():
        if isinstance(entry, dict):
            for name in {_name(key), _name(entry.get("name") or key)}:
                yield name, entry
    for entry in listed if isinstance(listed, list) else ():
        if isinstance(entry, dict):
            yield _name(_listed_name(entry)), entry


def _answers(entry: Any) -> bool:
    return isinstance(entry, dict) and (entry.get("enabled") is False or any(entry.get(key) for key in (*_ADDRESS, *_SECRET)))


def _grants(store: dict) -> set[tuple[str, Any]]:
    """What names each sign-in of *store*: its provider with its row's id, and with its refresh token."""
    rows = [(key, row) for key, listed in (store.get("credential_pool") or {}).items() for row in listed or ()]
    rows += [(key, state.get("tokens") or state) for key, state in (store.get("providers") or {}).items() if isinstance(state, dict)]
    return {(_name(key), row[field]) for key, row in rows if row.get("refresh_token") for field in ("id", "refresh_token") if row.get(field)}


def _home(path: Path, account: Path | None = None) -> _Home:
    """What *path* has. *account*: the folder that upstream moves a sign-in to that both homes have
    (``heal_forked_single_use_oauth_grants``, at the first load); it counts as there already."""
    from agent.credential_persistence import is_borrowed_credential_source
    from agent.secret_scope import build_profile_secret_scope
    from agent_runtime.secret_files import secret_files
    from agent_runtime.upstream_doors import load_auth_store
    from hermes_cli.auth import PROVIDER_REGISTRY
    from hermes_cli.env_loader import hydrate_profile_secret_sources

    config, store = _yaml(path), load_auth_store(path / "auth.json")
    moves = _grants(load_auth_store(account / "auth.json")) if account else set()
    claude = secret_files.view(path / ".anthropic_oauth.json").exists() and not (account and (
        secret_files.view(account / ".anthropic_oauth.json").exists() or any(name == "anthropic" for name, _ in moves)))
    # A row upstream writes for a key in an .env, or for Claude's file, tells where a sign-in was once READ, not that it
    # is saved here. MUTATION: count them and test_a_key_is_found_wherever_it_was_saved's third
    # message is refused.
    rows = {_name(key) for key, listed in (store.get("credential_pool") or {}).items() for row in listed or ()
            if not (row.get("source") == "hermes_pkce" or is_borrowed_credential_source(row.get("source"), key))
            and not {(_name(key), row.get("id")), (_name(key), row.get("refresh_token"))} & moves}
    rows |= {_name(key) for key, state in (store.get("providers") or {}).items()
             if state and (_name(key), (state.get("tokens") or state).get("refresh_token")) not in moves}
    rows |= {_name(key) for key, sources in (store.get("suppressed_sources") or {}).items() if set(sources or ()) - {"claude_code"}}
    hydrate_profile_secret_sources(path)
    secrets = build_profile_secret_scope(path)
    keys = {_name(name) for name, provider in PROVIDER_REGISTRY.items() if any(secrets.get(v) for v in provider.api_key_env_vars)}
    keys |= {name for variable, name in _VARIABLES.items() if secrets.get(variable)}
    keys |= {"anthropic"} if claude else set()
    entries = list(_entries(config))
    off = {name for name, entry in entries if entry.get("enabled") is False}
    return _Home(path, config, frozenset(rows | keys | {name for name, entry in entries if _answers(entry)}), frozenset(rows | off))


def _shared(connections: _Home, account: _Home, own: Path) -> _Shared:
    from agent.custom_entry_pool import builtin_pool_address
    from hermes_cli.fallback_config import get_fallback_chain
    from utils import same_base_url_origin

    config = _yaml(own) if own != account.path else {}
    pinned: dict[str, Path] = {}
    variables: dict[str, set[Path]] = {}

    def usable(entry: dict, home: _Home) -> bool:
        """Whether *entry* can be asked with what its own home has for it; it then settles its provider's home."""
        name = _name(entry.get("provider"))
        address = next((entry[key] for key in _ADDRESS if entry.get(key)), "")
        # Eternia writes a default with its provider's own address, where any key of that provider may go.
        # MUTATION: skip that and test_a_default_at_the_providers_own_address is refused the account's key.
        if address and name not in ("", "auto", "custom") and not same_base_url_origin(address, builtin_pool_address(name) or ""):
            elsewhere = home is account and (name in connections.settled or (
                own == connections.path and name in connections.answers and name not in account.answers))
            if elsewhere or pinned.setdefault(name, home.path) != home.path:
                return False
        for key in ("key_env", "api_key_env"):
            if entry.get(key):
                variables.setdefault(str(entry[key]), set()).add(home.path)
        return True

    model = None
    if not _default(config):
        model = next((home.path for home in (connections, account) if (block := _default(home.config)) and usable(block, home)), None)
    chain = None
    if not get_fallback_chain(config):
        listed, home = next(((listed, home) for home in (connections, account) if (listed := get_fallback_chain(home.config))), (None, account))
        chain = None if listed is None else tuple(entry for entry in listed if usable(entry, home))
    shared = _Shared((connections, account), model, chain, pinned, variables)
    for home in shared.homes:
        for name, entry in _entries(home.config):
            for key in ("key_env", "api_key_env"):
                if entry.get(key) and shared.home_of(name) == home.path:
                    variables.setdefault(str(entry[key]), set()).add(home.path)
    return shared


def _default(config: dict) -> dict:
    block = config.get("model")
    block = {"default": block} if isinstance(block, str) else block
    return block if isinstance(block, dict) and block.get("default") else {}


def _yaml(home: Path) -> dict:
    from utils import load_yaml_file_readonly

    try:
        read = load_yaml_file_readonly(home / "config.yaml")
    except Exception:  # the view of it, which the turn reads, says why
        return {}
    return read if isinstance(read, dict) else {}
