"""Which of an install's two homes a provider is resolved in.

Eternia's Connections saves in its serve's profile (``profiles/base``); older sign-ins and keys may be in the account
folder, the root that profile lies in. A provider is resolved whole in ONE of them (:meth:`_Shared.home_of`): address, key,
sign-in and switches, so a key never goes to an address it was not saved for. Nothing is copied between them.

What an agent has of its own comes before both (``own_accounts``): its provider is then held back from the homes
(``key_addresses``) and resolved in the agent's own profile, whole.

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
from agent_runtime.observability import FOLDERS, work_summed
from agent_runtime.providers.own_accounts import OwnAccounts, own_accounts
from agent_runtime.providers.provider_entries import (
    ADDRESS as _ADDRESS, VARIABLES as _VARIABLES, listed_name, provider_entries as _provider_entries, provider_name as _provider_name)
from agent_runtime.vocabulary import read_once, real_path

__layer__ = "stores"

_SECRET = ("api_key", "key_env", "api_key_env", "key_cmd")
_DEFINITIONS = ("providers", "custom_providers", "model_catalog")
_STANDS_IN = re.compile(r"(CONNECTIONS|ACCOUNT)__(.+)")  # a key's name with the home it is read in (``standing_in``)
_THE_COPY = "account_folder"  # among the sources upstream leaves out: the copy of a sign-in or key in that folder


class _Home(NamedTuple):
    """What one home has. Names are canonical (:func:`_provider_name`)."""

    path: Path
    config: dict
    answers: frozenset[str]  # anything saved for the provider, a removal and a switch-off included
    settled: frozenset[str]  # of those, what upstream reads from its auth.json whoever asks, and the switched off
    off: frozenset[str]
    elsewhere: frozenset[str]  # what it has an address for that is not the provider's own


class _Shared(NamedTuple):
    """Both homes, and what follows for the agent whose profile is asked for."""

    homes: tuple[_Home, _Home]  # Connections, the account folder
    model: Path | None  # the home whose default model it runs on; None: it has its own, or neither home has one
    fallbacks: tuple[Path, tuple[dict, ...]] | None  # the shared list and its home, None when it has its own or neither home has one
    pinned: dict[str, Path]  # the home of each provider a default or fallback in use has an address for
    own: Path  # that agent's profile
    mine: OwnAccounts  # what that agent has of its own, which comes first

    def home_of(self, provider: str) -> Path:
        """The home *provider* is resolved in, whole. The address of a shared default or fallback decides, then Connections
        if anything was saved, removed or switched off there, then the account folder."""
        name, (connections, account) = _provider_name(provider), self.homes
        # MUTATION: skip the pins and test_a_key_goes_to_no_address_it_was_not_saved_for asks the account's with Connections' key.
        return self.pinned.get(name) or (connections if name in connections.answers else account).path

    def off_for_all_of(self, variable: str) -> bool:
        """Whether *variable* is a provider's key and every provider whose key it is is switched off."""
        names = variable_providers(variable)
        return bool(names) and all(map(self.is_off, names))

    def is_off(self, provider: str) -> bool:
        name, home = _provider_name(provider), self.home_of(provider)
        return name in self.homes[0].off or any(name in held.off for held in self.homes if held.path == home)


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
    head = Path(real_path(get_hermes_head_home().expanduser()))
    return head if head.parent == Path(real_path(root)) / "profiles" else None


def shared_homes(own: Path | None = None) -> _Shared | None:
    """Both homes as the agent whose profile is at *own* reads them; None when there is one home. Without *own*, as the
    run on hand reads them: only one that borrows its sign-ins, as every turn does. The serve's own reads are its own."""
    from hermes_constants import get_default_hermes_root, get_hermes_home

    # Asked some three hundred times while a helper looks for a model: the folders are worked out once a run.
    root = get_default_hermes_root()
    held, asked = _HELD.get(), ("asked", own, root, get_hermes_home(), get_hermes_auth_home(), get_hermes_head_home())
    if held is not None and asked in held:
        return held[asked]
    if held is None:  # no run is on hand: a list of tools or a chat's opening asks as often, for one answer
        with work_summed(FOLDERS):
            return read_once(asked, lambda: _shared_homes_now(own, Path(real_path(root)), get_hermes_home()))
    with work_summed(FOLDERS):
        shared = _shared_homes_now(own, Path(real_path(root)), get_hermes_home())
    if shared is not None:
        held[asked] = shared
    return shared


def _shared_homes_now(own: Path | None, root: Path, bound_own: Path) -> _Shared | None:
    if (connections := connections_home(root)) is None or (own is None and bound_home() not in (connections, root)):
        return None
    own, held = Path(real_path(own or bound_own)), _HELD.get()
    if held is not None and (own, root) in held:
        return held[own, root]
    shared = _shared_between(read_once(("provider home", connections, root), lambda: _home(connections, root)),
                             read_once(("provider home", root), lambda: _home(root)), own)
    if held is not None:
        held[own, root] = shared
    return shared


def switched_off(provider: str) -> bool:
    """Whether *provider* is switched off for the run on hand, whose main model is refused then."""
    if shared := shared_homes():
        return shared.is_off(provider)
    return (bound := bound_home()) is not None and any(
        name == _provider_name(provider) and entry.get("enabled") is False for name, entry in _provider_entries(_yaml(bound)))


def end_in_both_homes(provider: str) -> None:
    """What was signed out of or removed in Connections is over for every agent, though the account folder has a copy: the
    copy stays, for whoever uses that folder without Eternia, and Connections answers for the provider from here on."""
    from hermes_cli.auth import suppress_credential_source

    if own_serve_home() is not None:
        suppress_credential_source(provider, _THE_COPY)


def ended_in(home: Path) -> frozenset[str]:
    """The providers :func:`end_in_both_homes` was asked for in *home*. A later sign-in or key there is used all the same."""
    from agent_runtime.upstream_doors import load_auth_store

    marked = load_auth_store(home / "auth.json").get("suppressed_sources")
    return frozenset(_provider_name(name) for name, sources in (marked.items() if isinstance(marked, dict) else ()) if _THE_COPY in (sources or ()))


def own_serve_home() -> Path | None:
    """Connections' home, when it is Eternia's own serve that reads and not an agent's turn."""
    from hermes_constants import get_default_hermes_root, get_hermes_home

    home = get_hermes_home().resolve()
    return home if bound_home() is None and connections_home(get_default_hermes_root()) == home else None


def bound_home() -> Path | None:
    home = get_hermes_auth_home()
    return Path(home).expanduser().resolve() if home else None


def secret_homes(shared: _Shared, variable: str) -> tuple[Path, ...]:
    """Where *variable* may be read, the first that has it: the home of the provider whose key it is, both when it is no
    provider's. A name that several providers share is not read where another of them is asked at an address of its own."""
    if (standing := _STANDS_IN.match(variable)) is not None:
        return (shared.homes[standing[1] == "ACCOUNT"].path,)
    if shared.off_for_all_of(variable):  # MUTATION: leave this out and test_a_provider_that_is_switched_off_helps_nobody has its key.
        return ()
    names = {name for name in variable_providers(variable) if name not in shared.homes[0].off}
    found = [home for home in shared.homes if not names or home.path in {shared.home_of(name) for name in names}]
    # MUTATION: leave ``elsewhere`` out and "one name for two providers, one at an address" sends Connections' key there.
    return tuple(home.path for home in found if not any(
        name in other.elsewhere for other in found if other is not home for name in names if shared.home_of(name) == other.path))


def variable_home(shared: _Shared, variable: str) -> Path | None:
    """The home that *variable* is read in; None when it is set in none."""
    from agent.secret_scope import build_profile_secret_scope

    name = stands_in(variable)
    return next((home for home in secret_homes(shared, variable) if (build_profile_secret_scope(home).get(name) or "").strip()), None)


def stands_in(variable: str) -> str:
    """*variable* without the home it is read in."""
    return _STANDS_IN.sub(r"\2", variable)


def standing_in(shared: _Shared, home: Path, entry: Any) -> Any:
    """*entry*, a definition or a model block of *home*, with the name of its key as that home has it, where the name alone is
    read in the other one: an endpoint is asked with the key that stands beside it."""
    if not isinstance(entry, dict):
        return entry
    side = "ACCOUNT" if home == shared.homes[1].path else "CONNECTIONS"
    # MUTATION: answer ``entry`` and "the account's endpoint, its key's name in both" is refused or asked with the wrong key.
    def read_elsewhere(variable: str) -> bool:
        # MUTATION: leave the agent's own out and test_an_agents_own_key_goes_to_no_shared_endpoint sends it there.
        return shared.off_for_all_of(variable) or variable_home(shared, variable) not in (None, home) or (
            variable in shared.mine.variables or bool(variable_providers(variable) & shared.mine.providers))
    return {key: f"{side}__{value}" if key in ("key_env", "api_key_env") and value and read_elsewhere(str(value)) else value
            for key, value in entry.items()}


def variable_providers(variable: str) -> set[str]:
    """The providers whose key or address *variable* is."""
    from hermes_constants import hermes_home_key

    plain = re.sub(r"_\d+$", "", variable)
    # A list of models asks for every provider's keys: each asking went through every provider again.
    named = read_once(("variables' providers", hermes_home_key()), _variables_providers)
    return set(named.get(plain, ())) | ({_VARIABLES[plain]} if plain in _VARIABLES else set())


def _variables_providers() -> dict[str, set[str]]:
    from hermes_cli.auth import PROVIDER_REGISTRY

    found: dict[str, set[str]] = {}
    for name, provider in PROVIDER_REGISTRY.items():
        for variable in {*provider.api_key_env_vars, provider.base_url_env_var} - {None, ""}:
            found.setdefault(variable, set()).add(_provider_name(name))
    return found


def shared_definitions(shared: _Shared, configs: dict[Path, dict]) -> dict[str, Any]:
    """The provider definitions in the two homes' *configs*, each from its provider's home. An entry with neither address
    nor key (a timeout, a chosen source) also counts from the other one, where that home has no entry."""
    named = {path: {name for name, _entry in _provider_entries(config)} for path, config in configs.items()}

    def ours(path: Path, name: str, entry: Any) -> bool:
        home = shared.home_of(name)
        return home == path or not (_answers(entry) or _provider_name(name) in named[home])

    found: dict[str, Any] = {}
    for path, config in reversed(configs.items()):
        if isinstance(providers := config.get("providers"), dict):
            found["providers"] = {**found.get("providers", {}), **{k: standing_in(shared, path, v) for k, v in providers.items() if ours(path, k, v)}}
        if isinstance(listed := config.get("custom_providers"), list):
            found["custom_providers"] = [standing_in(shared, path, entry) for entry in listed if ours(path, listed_name(entry), entry)] + found.get("custom_providers", [])
        if "model_catalog" in config:
            found["model_catalog"] = config["model_catalog"]
    return found


def _answers(entry: Any) -> bool:
    return isinstance(entry, dict) and (entry.get("enabled") is False or any(entry.get(key) for key in (*_ADDRESS, *_SECRET)))


def _grants(store: dict) -> set[tuple[str, Any]]:
    """What names each sign-in of *store*: its provider with its row's id, and with its refresh token."""
    rows = [(key, row) for key, listed in (store.get("credential_pool") or {}).items() for row in listed or ()]
    rows += [(key, state.get("tokens") or state) for key, state in (store.get("providers") or {}).items() if isinstance(state, dict)]
    return {(_provider_name(key), row[field]) for key, row in rows if row.get("refresh_token") for field in ("id", "refresh_token") if row.get(field)}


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
    rows = {_provider_name(key) for key, listed in (store.get("credential_pool") or {}).items() for row in listed or ()
            if not (row.get("source") == "hermes_pkce" or is_borrowed_credential_source(row.get("source"), key))
            and not {(_provider_name(key), row.get("id")), (_provider_name(key), row.get("refresh_token"))} & moves}
    rows |= {_provider_name(key) for key, state in (store.get("providers") or {}).items()
             if state and (_provider_name(key), (state.get("tokens") or state).get("refresh_token")) not in moves}
    rows |= {_provider_name(key) for key, sources in (store.get("suppressed_sources") or {}).items() if set(sources or ()) - {"claude_code"}}
    hydrate_profile_secret_sources(path)
    secrets = build_profile_secret_scope(path)
    keys = {_provider_name(name) for name, provider in PROVIDER_REGISTRY.items() if any(secrets.get(v) for v in provider.api_key_env_vars)}
    keys |= {name for variable, name in _VARIABLES.items() if secrets.get(variable)}
    keys |= {"anthropic"} if claude else set()
    entries = list(_provider_entries(config))
    off = {name for name, entry in entries if entry.get("enabled") is False}
    elsewhere = {name for name, entry in (*entries, *((_provider_name(block.get("provider")), block) for block in (_default(config), *_fallbacks(config))))
                 if _foreign(entry, name)}
    elsewhere |= {_provider_name(name) for name, provider in PROVIDER_REGISTRY.items() if provider.base_url_env_var
                  and _foreign({"base_url": secrets.get(provider.base_url_env_var)}, _provider_name(name))}
    return _Home(path, config, frozenset(rows | keys | {name for name, entry in entries if _answers(entry)}), frozenset(rows | off),
                 frozenset(off), frozenset(elsewhere))


def _foreign(entry: dict, name: str) -> bool:
    """Whether *entry* has an address other than the provider's own."""
    from agent.custom_entry_pool import builtin_pool_address
    from utils import same_base_url_origin

    address = next((entry[key] for key in _ADDRESS if entry.get(key)), "")
    return bool(address) and not same_base_url_origin(str(address), builtin_pool_address(name) or "")


def _fallbacks(config: dict) -> list[dict]:
    from hermes_cli.fallback_config import get_fallback_chain

    return get_fallback_chain(config)


def _shared_between(connections: _Home, account: _Home, own: Path) -> _Shared:
    config = _yaml(own) if own != account.path else {}
    pinned: dict[str, Path] = {}
    # A provider that is switched off in Connections is off for everybody.
    mine = own_accounts(own, config, [(home.path, home.config) for home in (connections, account)]).without(connections.off) if (
        own not in (connections.path, account.path)) else OwnAccounts()

    def usable(entry: dict, home: _Home, *, besides: frozenset[str] = frozenset()) -> bool:
        """Whether *entry* can be asked with what its own home has for it; it then settles its provider's home."""
        name = _provider_name(entry.get("provider"))
        # Eternia writes a default with its provider's own address, where any key of that provider may go.
        # MUTATION: skip that and test_a_default_at_the_providers_own_address is refused the account's key.
        if name not in ("", "auto", "custom") and _foreign(entry, name):
            if name in besides:
                return False
            elsewhere = home is account and (name in connections.settled or (
                own == connections.path and name in connections.answers and name not in account.answers))
            if elsewhere or pinned.setdefault(name, home.path) != home.path:
                return False
        return True

    # An entry that is there and empty tells nothing: an older Hermes wrote ``fallback_providers: []`` into every profile.
    # MUTATION: count it as emptied and test_an_empty_list_an_older_hermes_wrote_is_no_answer reddens.
    model = None
    if not _default(config):
        model = next((home.path for home in (connections, account) if (block := _default(home.config)) and usable(block, home)), None)
        mine = mine.without(pinned)  # a shared default at an address of its own is one whole with its key
    chain = None
    if not _fallbacks(config):
        listed, home = next(((listed, home) for home in (connections, account) if (listed := _fallbacks(home.config))), (None, account))
        chain = None if listed is None else (home.path, tuple(entry for entry in listed if usable(entry, home, besides=mine.providers)))
        main = _default(config) or next((_default(home.config) for home in (connections, account) if home.path == model), {})
        # MUTATION: leave this out and test_an_own_account_that_fails_spends_nobody_elses is answered by the shared fallback.
        if chain and (_provider_name(main.get("provider")) in mine.providers or any(_default(config).get(key) for key in _SECRET)):
            chain = (home.path, tuple(entry for entry in chain[1] if _provider_name(entry.get("provider")) in mine.providers))
    return _Shared((connections, account), model, chain, pinned, own, mine)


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
