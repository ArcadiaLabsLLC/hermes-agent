"""Where a key or sign-in of an install's homes may be sent: to its provider's own address, or to one saved in the same
home as the key. An address from anywhere else (the agent's own config or ``.env``: its model, a fallback, a helper) gets
none: the provider, or the key's name, is held back from that agent, and what it has of its own is used instead.

This holds the KEY back, not the address, so it is one rule for every reader, however the address got there.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

from agent_runtime.providers.homes import _HELD, _name, _yaml, bound_home, shared_homes, variable_home, variable_providers

__layer__ = "stores"

_INSTALLS_OWN = ("providers", "custom_providers", "model_catalog")  # an agent's own are not read (``configuration.filled_from_the_install``)
_AN_ADDRESS = re.compile(r"(^|_)(url|endpoint|api)$|baseUrl$")
# The address variables that a turn, or a voice in it, reads from the agent's own ``.env``; every other one is asked of the
# homes (``credentials.provider_secret``). The portal is also where Nous renews a sign-in.
_OWN_ENV = {"HERMES_CODEX_BASE_URL": ("openai-codex",), "NOUS_INFERENCE_BASE_URL": ("nous",), "NOUS_PORTAL_BASE_URL": ("nous",),
            "HERMES_PORTAL_BASE_URL": ("nous",), "OPENAI_BASE_URL": ("openai-api",), "HERMES_XAI_BASE_URL": ("xai", "xai-oauth"),
            "XAI_BASE_URL": ("xai", "xai-oauth"), "XAI_STT_BASE_URL": ("xai", "xai-oauth"), "GEMINI_BASE_URL": ("gemini",)}
_A_VARIABLE = re.compile(r"\$\{?(\w+)")


class _Kept(NamedTuple):
    providers: frozenset[str] = frozenset()
    variables: frozenset[str] = frozenset()


class _Address(NamedTuple):
    url: str
    providers: tuple[str, ...]
    variables: frozenset[str]  # the names its block takes a key from
    key: str = ""  # the key written in its block
    default: bool = False  # the agent's own default model's


def provider_kept(provider: Any, own: Path | None = None) -> bool:
    """Whether the homes' keys and sign-ins of *provider* are held back from the agent at *own* (the one on hand). Of the
    nameless ``custom``: whether any key's name is."""
    kept = _kept(own)
    return bool(kept.variables) if provider == "custom" else bool(provider) and _name(provider) in kept.providers


def without_kept(pools: dict[str, Any]) -> dict[str, Any]:
    """*pools*, by provider, without those held back from the agent on hand."""
    kept = _kept().providers
    return {name: rows for name, rows in pools.items() if _name(name) not in kept} if kept else pools


def variable_kept(variable: str) -> bool:
    """The same for a key by its variable's name."""
    kept = _kept()
    return variable in kept.variables or bool(kept.providers & variable_providers(variable))


def _kept(own: Path | None = None) -> _Kept:
    from hermes_constants import get_hermes_home

    bound, own = bound_home(), (own or get_hermes_home()).resolve()
    if bound is None:
        return _Kept()
    held = _HELD.get()
    if held is not None and ("kept", own, bound) in held:
        return held["kept", own, bound]
    shared, homes = _homes(own, bound)
    known = {home: list(_addresses(home)) for home in homes}
    providers: set[str] = set()
    variables: set[str] = set()
    for address in known[own] if own in known else (*_in_config(own, but=_INSTALLS_OWN), *_in_env(own, _OWN_ENV)):
        # MUTATION: hold nothing back here and test_an_address_of_the_agents_own_gets_no_shared_key is red.
        named = {name for asked in address.providers for name in (_defaults((own, *homes)) if asked == "main" else {asked})}
        providers |= {name for name in named
                      if not (address.default and _left_over(address.url, name))
                      and not _allowed(address.url, name, shared.home_of(name) if shared else bound, own, known)}
        for variable in address.variables:
            home = variable_home(shared, variable) if shared else bound
            keyed = home is None or home == own or any(variable in other.variables and _same(other.url, address.url) for other in known[home])
            if not keyed and not any(_own_address(address.url, name) for name in variable_providers(variable)):
                variables.add(variable)
    kept = _Kept(frozenset(providers), frozenset(variables))
    if held is not None:
        held["kept", own, bound] = kept
    return kept


def key_may_go(url: Any, key: Any) -> bool:
    """Whether *key* may be sent to *url*, an address that met it late (a helper's, that takes its parent's key along; a stored
    chat's). Of a key that is none of the homes', or the agent's own as well: yes."""
    from hermes_constants import get_hermes_home

    bound = bound_home()
    if bound is None or not url or not isinstance(key, str) or not key:
        return True
    own = get_hermes_home().resolve()
    _shared, homes = _homes(own, bound)
    if own not in homes and (key in _secrets(own).values() or key in _texts(_config(own))):
        return True
    known = {home: list(_addresses(home)) for home in homes}
    owners = [(home, _keyed(home, key, known[home])) for home in homes]
    if not any(names or variables or places for _home, (names, variables, places) in owners):
        return True
    return any(any(_same(url, place) for place in places) or any(_allowed(url, name, home, own, known) for name in names) or any(
        variables & other.variables and _same(other.url, url) for other in known[home]) for home, (names, variables, places) in owners)


def refuse_shared_key_at(url: Any, key: Any) -> None:
    # MUTATION: return here and test_a_helper_does_not_take_a_shared_key_along sends it.
    if not key_may_go(url, key):
        raise ValueError("The address of this helper or model was not saved together with your key, so nothing was sent. Give it a key "
                         "of its own, or leave its address out.")


def _keyed(home: Path, key: str, addresses: list[_Address]) -> tuple[set[str], set[str], list[str]]:
    """What *key* is in *home*: the providers it is of, the variables it is under, the addresses it is written beside."""
    from agent_runtime.upstream_doors import load_auth_store

    variables = {name for name, value in _secrets(home).items() if value.strip() == key}
    store = load_auth_store(home / "auth.json")
    names = {name for variable in variables for name in variable_providers(variable)}
    for section in ("credential_pool", "providers"):
        names |= {_name(name) for name, held in (store.get(section) or {}).items() if key in _texts(held)}
    return names, variables, [address.url for address in addresses if address.key == key]


def _texts(held: Any) -> Iterator[str]:
    if isinstance(held, str):
        yield held
    for inner in held.values() if isinstance(held, dict) else held if isinstance(held, list) else ():
        yield from _texts(inner)


def _secrets(home: Path) -> dict[str, str]:
    from agent.secret_scope import build_profile_secret_scope

    return build_profile_secret_scope(home)


def _homes(own: Path, bound: Path) -> tuple[Any, tuple[Path, ...]]:
    shared = shared_homes(own)
    homes = tuple(home.path for home in shared.homes) if shared else ()
    return (shared, homes) if bound in homes else (None, (bound,))


def _allowed(url: str, name: str, keys: Path, own: Path, known: dict[Path, list[_Address]]) -> bool:
    return own == keys or _own_address(url, name) or any(
        name in other.providers and _same(other.url, url) for other in known[keys])


def _defaults(homes: tuple[Path, ...]) -> set[str]:
    """What a helper's ``provider: main`` may stand for."""
    blocks = [_yaml(home).get("model") for home in homes]
    return {_name(block["provider"]) for block in blocks if isinstance(block, dict) and block.get("provider")} - {"auto", "custom"}


def _same(a: str, b: str) -> bool:
    from utils import same_base_url_origin

    return same_base_url_origin(a, b)


def _left_over(url: str, name: str) -> bool:
    """Whether upstream leaves out the address of a default model, as another provider's, and asks *name* at its own."""
    from hermes_cli.route_identity import provider_owns_route

    return name == "xai-oauth" or (name in ("anthropic", "openai-codex") and not (name == "anthropic" and re.search("anthropic|coding", url.lower()))
                                   and provider_owns_route(name, url, {}, metadata=False) is False)


def _own_address(url: str, name: str) -> bool:
    """Whether *url* is the provider's own, a region's included. Never plain http, another port or a sign-in in the URL."""
    from urllib.parse import urlsplit

    from agent.custom_entry_pool import builtin_pool_address
    from hermes_cli.route_identity import provider_owns_route
    from utils import base_url_host_matches, base_url_hostname

    # MUTATION: ask only for None and a region of Google's is Vertex' own, whoever's project the address names.
    if not (stock := builtin_pool_address(name)):
        return False  # none that is the provider's for everybody: only a saved one counts
    if _same(url, stock):
        return True
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.port not in (None, 443) or "@" in parts.netloc:
        return False
    if name == "bedrock":
        return bool(re.fullmatch(r"bedrock-runtime(-fips)?\.[a-z0-9-]+\.amazonaws\.com(\.cn)?", base_url_hostname(url)))
    return base_url_host_matches(url, base_url_hostname(stock)) or any(
        provider_owns_route(asked, url, {}, metadata=False) is True for asked in (name, *(("xai",) if name == "xai-oauth" else ())))


def _in_config(home: Path, *, but: tuple[str, ...] = ()) -> Iterator[_Address]:
    """Every address *home*'s config has, at any depth, as a turn reads them: an ``${ADDRESS}`` by its value."""
    for section, value in _config(home).items():
        if section not in (*but, "mcp_servers"):
            yield from (found._replace(default=section == "model") for found in _in_block(section, value))


def _config(home: Path) -> dict:
    from agent_runtime.runtime_config import configuration_at

    # MUTATION: read the file as it is written (``_yaml``) and "the provider's own address by a name" is refused.
    try:
        return configuration_at(home)
    except Exception:  # the view of it, which the turn reads, says why
        return _yaml(home)


def _in_env(home: Path, variables: dict[str, tuple[str, ...]]) -> Iterator[_Address]:
    for variable, value in _secrets(home).items():
        if value and variable in variables:
            yield _Address(value, variables[variable], frozenset())


def _addresses(home: Path) -> Iterator[_Address]:
    """Every address one of the homes has."""
    from hermes_cli.auth import PROVIDER_REGISTRY

    yield from _in_config(home)
    yield from _in_env(home, {**_OWN_ENV, **{p.base_url_env_var: (_name(p.id),) for p in PROVIDER_REGISTRY.values() if p.base_url_env_var}})


def _in_block(key: str, block: Any) -> Iterator[_Address]:
    if isinstance(block, list):
        for entry in block:
            yield from _in_block(key, entry)
    if not isinstance(block, dict):
        return
    texts = {str(k): v for k, v in block.items() if isinstance(v, str) and v.strip()}
    urls = [v.strip() for k, v in texts.items() if _AN_ADDRESS.search(k) and ("://" in v or k == "base_url")]
    named = texts.get("provider") or texts.get("name") or key
    providers = tuple({_name(named), *(("openai-api",) if named.strip().lower() == "openai" else ())} - {"", "auto", "custom"})
    variables = frozenset(texts[k] for k in ("key_env", "api_key_env") if k in texts) | {
        found for text in texts.values() for found in _A_VARIABLE.findall(text)}
    yield from (_Address(url, providers, variables, texts.get("api_key", "").strip()) for url in urls)
    for inner, value in block.items():
        yield from _in_block(str(inner), value)
