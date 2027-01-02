"""Where a key or sign-in of an install's homes may be sent: to its provider's own address, or to one saved in the same
home as the key. An address from anywhere else (the agent's own config or ``.env``: its model, a fallback, a helper) gets
none: the provider, or the key's name, is held back from that agent, and what it has of its own is used instead.

Two checks. What the agent's setup says when a run reads it decides which keys it sees at all, so that it goes on with its
own (``provider_kept``). Where a client is made, its address and key are looked at as they are then (``key_may_go``),
wherever the address came from.

Its limit: a key that is written down is known by its value, so one that was replaced in Connections during a chat counts as
the agent's own until that chat reads its setup again.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import inspect
import logging
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

from agent_runtime.providers.homes import _HELD, _provider_name, _yaml, bound_home, ended_in, shared_homes, switched_off, variable_home, variable_providers
from agent_runtime.vocabulary import in_one_reading, read_once

__layer__ = "stores"

_INSTALLS_OWN = ("providers", "custom_providers", "model_catalog")  # an agent's own are not read (``configuration.filled_from_the_install``)
_AN_ADDRESS = re.compile(r"(^|_)(url|endpoint|api)$|baseUrl$")
# Not the guard itself (``key_may_go`` is): these let an agent go on with its own key, and cover a voice, a picture, a renewal.
# The address variables that a turn, or a voice in it, reads from the agent's own ``.env``; every other one is asked of the
# homes (``credentials.provider_secret``). The portal is also where Nous renews a sign-in.
_OWN_ENV = {"HERMES_CODEX_BASE_URL": ("openai-codex",), "NOUS_INFERENCE_BASE_URL": ("nous",), "NOUS_PORTAL_BASE_URL": ("nous",),
            "HERMES_PORTAL_BASE_URL": ("nous",), "OPENAI_BASE_URL": ("openai-api",), "HERMES_XAI_BASE_URL": ("xai", "xai-oauth"),
            "XAI_BASE_URL": ("xai", "xai-oauth"), "XAI_STT_BASE_URL": ("xai", "xai-oauth"), "GEMINI_BASE_URL": ("gemini",)}
_A_VARIABLE = re.compile(r"\$\{?(\w+)")
# One host, whoever reads it: with a backslash or a blank in it, one library asks another host than the next.
_PLAIN = re.compile(r"(?:[a-z][a-z0-9+.-]*://)?(?:[^/?#@\\\s]*@)?(?:[\w.-]+|\[[0-9a-f:.]+\])(?::\d*)?(?:[/?#][^\\\s]*)?", re.IGNORECASE)
_VERTEX = re.compile(r"https://([a-z0-9-]+-)?aiplatform\.googleapis\.com(:443)?(/[^\\\s]*)?", re.IGNORECASE)
_A_REGION = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
logger = logging.getLogger(__name__)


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
    kept = _kept_from(own)
    if provider == "custom":
        return bool(kept.variables)
    # A name is read with every provider and the config loaded, which may be what this sign-in is read for.
    # MUTATION: read it always and upstream's test_importing_auth_and_resolving_the_nous_token_read_no_config reads one.
    return bool(provider and kept.providers) and _provider_name(provider) in kept.providers


def pays_itself(provider: Any) -> bool:
    """Whether the agent on hand has an account of its own for *provider*, which is then the only one that is asked."""
    return bool(provider) and (shared := shared_homes()) is not None and _provider_name(provider) in shared.mine.providers


def answering_account(provider: Any) -> str | None:
    """Whose account answers for *provider* in the profile on hand: ``own``, the agent's; ``connections``; ``account_folder``,
    the older one beside it. None when none has one, it is switched off, or this Hermes was not started by Eternia."""
    if not provider or (shared := shared_homes()) is None or shared.is_off(provider):
        return None
    # MUTATION: leave this out and test_an_agents_page_says_whose_account_answers names Connections.
    if pays_itself(provider) or provider_kept(provider):
        return "own"
    name, path = _provider_name(provider), shared.home_of(provider)
    return next((word for word, home in zip(("connections", "account_folder"), shared.homes, strict=True)
                 if home.path == path and name in home.answers), None)


def own_account_refused(provider: Any) -> str | None:
    """What a person reads when the account that did not work is the agent's own; None when it is not."""
    from hermes_cli.models import provider_label

    account = f"a {provider_label(provider)} account"
    if provider == "custom" and (shared := shared_homes()) is not None:
        # A turn at a named endpoint knows it as ``custom``: the one the agent is set to.
        # MUTATION: leave this out and test_a_refused_key_of_an_own_endpoint_leads_to_no_other names Connections.
        account, provider = "an endpoint", next(iter(_defaults((shared.own,))), None)
    return (f"This agent has {account} of its own, and that one did not work. The one in Connections was "
            "not used. Correct this agent's own key or sign-in, or remove it so that the agent uses the one in Connections, then "
            "send the message again.") if pays_itself(provider) else None


def spares_the_shared(failed: Any, entry: Any) -> bool:
    """Whether the fallback *entry* is left out after *failed*, which the agent pays itself: the list is Connections', and so is
    the account it would spend. A list of the agent's own is its choice."""
    if not pays_itself(failed) or pays_itself((entry or {}).get("provider")):
        return False
    # MUTATION: answer ``True`` for a list of its own too and test_an_own_account_that_fails_spends_nobody_elses gets no answer.
    return (shared := shared_homes()) is not None and shared.fallbacks is not None


def own_sign_ins(provider: Any) -> Path | None:
    """The agent's own ``auth.json``, when its sign-in for *provider* is there: it is read, renewed and marked there."""
    shared = shared_homes()
    return shared.own / "auth.json" if shared and provider and _provider_name(provider) in shared.mine.signed_in else None


def without_kept(pools: dict[str, Any]) -> dict[str, Any]:
    """*pools*, by provider, without those held back from the agent on hand, and with its own in their place."""
    from agent_runtime.upstream_doors import load_auth_store

    if not (kept := _kept_from().providers):
        return pools
    signed_in = shared.mine.signed_in if (shared := shared_homes()) else frozenset()
    own = (load_auth_store(shared.own / "auth.json").get("credential_pool") or {}) if signed_in else {}
    return {**{name: rows for name, rows in pools.items() if _provider_name(name) not in kept},
            **{name: list(rows) for name, rows in own.items() if rows and _provider_name(name) in signed_in}}


def variable_kept(variable: str) -> bool:
    """The same for a key by its variable's name."""
    kept = _kept_from()
    return variable in kept.variables or bool(kept.providers & variable_providers(variable))


def _kept_from(own: Path | None = None) -> _Kept:
    from hermes_constants import get_hermes_home

    bound, own = bound_home(), (own or get_hermes_home()).resolve()
    if bound is None:
        return _Kept()
    held, asked_for = _HELD.get(), ("kept", own, bound, *_stamps(own))
    # MUTATION: leave the stamps out and "an address written while the turn runs" gets the shared key.
    if held is not None and asked_for in held:
        return held[asked_for]
    shared, homes = _homes(own, bound)
    known = {home: list(_known_addresses(home)) for home in homes}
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
    if shared:  # MUTATION: leave this out and test_an_agents_own_account_comes_first is asked with Connections'.
        providers |= shared.mine.providers
        variables |= shared.mine.variables
    kept = _Kept(frozenset(providers), frozenset(variables))
    if held is not None:
        held[asked_for] = kept
    return kept


def key_may_go(url: Any, key: Any) -> bool:
    """Whether *key* may be sent to *url*, an address that met it late (a helper's, that takes its parent's key along; a stored
    chat's). Of a key that is none of the homes', or the agent's own as well: yes. A key a command prints is known by that
    command, which is not run for it, and one that the agent's own setup has too also goes to the address beside it there; one
    that no setup has any more, since it was changed during the chat, goes nowhere new.
    This computer's Google sign-in, which no home has, goes to Google's Vertex."""
    from agent_runtime.upstream_doors import is_this_computers_google_sign_in
    from hermes_constants import get_hermes_home

    bound = bound_home()
    # MUTATION: leave the command out and test_a_key_from_a_command_stays_with_its_address reddens.
    command = _command_of(key)
    if bound is None or not url or not key:
        return True
    # MUTATION: leave this out and test_a_sign_in_that_is_fetched_stays_with_its_provider reddens.
    if is_this_computers_google_sign_in(key):
        return bool(_VERTEX.fullmatch(str(url).strip()))
    own = get_hermes_home().resolve()
    _shared, homes = _homes(own, bound)
    # MUTATION: leave the agent's own block out and test_an_agents_own_command_goes_to_its_own_address reddens.
    if own not in homes and (any(_same(url, place) for _names, places in _fetching(command, "", _expanded_config(own)) for place in places) if command
                             else key in _secrets(own).values() or key in _texts_within(_expanded_config(own))):
        return True
    known = {home: list(_known_addresses(home)) for home in homes}
    owners = [(home, _keyed(home, key, known[home])) for home in homes]
    if not any(names or variables or places for _home, (names, variables, places) in owners):
        # MUTATION: answer yes and test_a_known_provider_with_a_command_and_no_address_is_asked_at_its_own sends one to any address.
        return not command or any(True for _ in _fetching(command, "", _expanded_config(own)))
    return any(any(_same(url, place) for place in places) or any(_allowed(url, name, home, own, known) for name in names) or any(
        variables & other.variables and _same(other.url, url) for other in known[home]) for home, (names, variables, places) in owners)


def refuse_shared_key_at(url: Any, key: Any) -> None:
    from agent_runtime.providers.login_expiry import NamedProviderNotConfiguredError
    from agent_runtime.providers.provider_refusal_verdict import PROVIDER_UNAVAILABLE_REASON

    # MUTATION: return here and test_a_helper_does_not_take_a_shared_key_along sends it.
    if not key_may_go(url, key):
        raise NamedProviderNotConfiguredError(
            "The address of this helper or model was not saved together with your key, so nothing was sent. Give it a key of its own, "
            "or leave its address out.", provider="", credentials_reason=PROVIDER_UNAVAILABLE_REASON)


def _on_one_host(response: Any, **_: Any) -> None:
    """A voice provider's key stays on the host it was set for, whichever header it is in: ``requests``' rule for ``Authorization``."""
    from requests import Session
    from requests.compat import urljoin

    with Session() as session:
        place = session.get_redirect_target(response)
        if place and session.should_strip_auth(response.url, urljoin(response.url, place)):
            raise RuntimeError("The address of this voice provider sends its requests on to another one. Your key was not sent there. "
                               "Set the address that it sends them on to, if it is the provider's.")


def _post(*args: Any, **kwargs: Any) -> Any:
    import requests

    return requests.post(*args, hooks={"response": _on_one_host}, **kwargs)  # noqa: S113  (the caller's)


requests_on_one_host = SimpleNamespace(post=_post)  # for a function's own ``import requests``


def post_json_on_one_host(url: str, payload: dict[str, Any], headers: dict[str, str]) -> Any:
    """``speech.synthesis.providers._post_json``, for a provider whose key is in a header of its own."""
    return _post(url, headers=headers, json=payload, timeout=60, stream=True)


def region_is_a_name(provider: str, label: str, settings: str) -> Callable[[Callable[..., str]], Callable[..., str]]:
    """For upstream's way to a cloud region, which becomes a part of the address: what is not a region's name is refused, by
    the name of its setting. No other region, key or model is taken for it. Nothing set is upstream's own default."""
    def named(resolve: Callable[..., str]) -> Callable[..., str]:
        @functools.wraps(resolve)
        def checked(*args: Any, **kwargs: Any) -> str:
            from agent_runtime.providers.login_expiry import NamedProviderNotConfiguredError
            from agent_runtime.providers.provider_refusal_verdict import PROVIDER_UNAVAILABLE_REASON

            region = resolve(*args, **kwargs)
            # MUTATION: return here and test_what_is_no_region_is_refused builds an address; ``match`` with a ``$``: its line break.
            if not _A_REGION.fullmatch(region):
                raise NamedProviderNotConfiguredError(
                    f"The region set for {label} is not a region's name, so nothing was sent. A region has only small letters, digits "
                    f"and dashes. Correct {settings}, then send the message again.",
                    provider=provider, credentials_reason=PROVIDER_UNAVAILABLE_REASON)
            return region
        return checked
    return named


def without_a_shared_key_elsewhere(resolve: Callable[..., tuple[Any, Any]]) -> Callable[..., tuple[Any, Any]]:
    """*resolve*, upstream's one way to a helper's or fallback's ``(client, model)``: no client, as for a provider without a
    key, when the address and key it came to do not belong together, or the provider is switched off. The next model in line
    is then asked."""
    @functools.wraps(resolve)
    def checked(provider: Any, *args: Any, **kwargs: Any) -> tuple[Any, Any]:
        client, model = resolve(provider, *args, **kwargs)
        # MUTATION: leave this out and test_a_provider_that_is_switched_off_helps_nobody is asked.
        asked = {provider, *(getattr(client, f"_hermes_aux_{by}_provider", "") for by in ("effective", "backend"))} if client else ()
        if any(switched_off(name) for name in asked if name and isinstance(name, str)):
            return None, None
        # MUTATION: skip this and test_a_helpers_client_is_looked_at_where_it_is_made has the shared key.
        if client is None or key_may_go(str(getattr(client, "base_url", None) or ""), _key_in(client)):
            return client, model
        logger.warning("%s was not asked: its address was not saved together with its key", provider)
        return None, None
    return checked


def _key_in(client: Any) -> Any:
    """The key *client* sends, or what fetches it: the SDK keeps that apart and its ``api_key`` empty, and a client that is
    awaited has upstream's step around it (``auxiliary_async_rebuild.async_api_key``)."""
    # Static: upstream's stand-in for a client, where it only asks whether there is one, refuses any other look.
    # MUTATION: use ``getattr`` and test_resolve_minimax_oauth_probe_reads_raw_state_no_refresh reddens.
    fetch = inspect.getattr_static(inspect.getattr_static(client, "_real_client", client), "_api_key_provider", None)
    if not callable(fetch):
        return getattr(client, "api_key", None)
    # MUTATION: give ``fetch`` alone and the awaited client in test_a_key_from_a_command_stays_with_its_address reddens.
    return inspect.getclosurevars(fetch).nonlocals.get("provider", fetch) if inspect.iscoroutinefunction(fetch) else fetch


def named_with_the_setup(cache_key: Callable[..., tuple]) -> Callable[..., tuple]:
    """*cache_key*, the name upstream keeps a helper's client under for as long as the process runs, with the state of the
    setups it was made from: a switch, a key or an address that is changed since makes a new one."""
    @functools.wraps(cache_key)
    def named(*args: Any, **kwargs: Any) -> tuple:
        from hermes_constants import get_hermes_home

        if (bound := bound_home()) is None:
            return cache_key(*args, **kwargs)
        _shared, homes = _homes(get_hermes_home().resolve(), bound)
        # MUTATION: leave these out and a provider that is switched off goes on helping with the client it had; the rows, and
        # test_a_key_that_is_removed_helps_nobody.
        return (*cache_key(*args, **kwargs), *_stamps(get_hermes_home().resolve(), *homes), *map(_row_identities, homes))
    return named


def _row_identities(home: Path) -> frozenset[tuple]:
    """Which keys and sign-ins *home* has, by their ids. A key put in place of another counts, by its hash; a sign-in that is
    renewed is the same one, with the client it has."""
    from agent_runtime.upstream_doors import load_auth_store

    store = load_auth_store(home / "auth.json")
    rows = [(name, row) for name, listed in (store.get("credential_pool") or {}).items() for row in listed or () if isinstance(row, dict)]
    return frozenset((name, row.get("id"), "" if row.get("refresh_token") else hashlib.sha256(str(row.get("access_token")).encode()).hexdigest())
                     for name, row in rows) | frozenset((name, None, "") for name, held in (store.get("providers") or {}).items() if held) | frozenset(
                         (name, None, "ended") for name in ended_in(home))


def _keyed(home: Path, key: Any, addresses: list[_Address]) -> tuple[set[str], set[str], list[str]]:
    """What *key* is in *home*: the providers it is of, the variables it is under, the addresses it is written beside."""
    from agent.credential_source import MINIMAX_OAUTH, credential_source
    from agent_runtime.upstream_doors import load_auth_store

    if command := _command_of(key):
        return {name for names, _places in _fetching(command, "", _expanded_config(home)) for name in names}, set(), []
    if credential_source(key) == MINIMAX_OAUTH:
        return {"minimax-oauth"} & set(load_auth_store(home / "auth.json").get("providers") or {}), set(), []
    variables = {name for name, value in _secrets(home).items() if value.strip() == key}
    store = load_auth_store(home / "auth.json")
    names = {name for variable in variables for name in variable_providers(variable)}
    for section in ("credential_pool", "providers"):
        names |= {_provider_name(name) for name, held in (store.get(section) or {}).items() if key in _texts_within(held)}
    return names, variables, [address.url for address in addresses if address.key == key]


def _command_of(key: Any) -> str:
    """The command that prints *key* (``key_cmd``), for a key that is fetched when it is sent."""
    from agent.credential_source import KEY_CMD, credential_source

    return key.cache_identity.removeprefix("cmd:") if credential_source(key) == KEY_CMD else ""


def _fetching(command: str, name: str, block: Any) -> Iterator[tuple[tuple[str, ...], list[str]]]:
    """Of each block that takes its key from *command*: the names of its provider, and the addresses in it."""
    if isinstance(block, dict) and str(block.get("key_cmd") or "").strip() == command:
        yield _named(name, block), _addresses_in(block)
    for inner, value in block.items() if isinstance(block, dict) else [(name, entry) for entry in block] if isinstance(block, list) else ():
        yield from _fetching(command, str(inner), value)


def configuration_of(home: Path) -> dict:
    """*home*'s config. Working out one model and its key asks for it a dozen times (``serve.lifecycle.turn_steps``): then each
    asking gets its own copy of one reading, as long as the two files it is made of stand."""
    from agent_runtime.runtime_config import configuration_at

    if not in_one_reading():
        return configuration_at(home)
    # MUTATION: leave the stamps out and test_one_look_for_a_model_reads_each_config_once goes on with the old address.
    return copy.deepcopy(read_once(("configuration", home, *_stamps(home)), lambda: configuration_at(home)))


def _stamps(*homes: Path) -> Iterator[tuple[int, int] | None]:
    """The date and size of each home's two setup files."""
    for path in (home / name for home in homes for name in ("config.yaml", ".env")):
        try:
            yield (found := path.stat()).st_mtime_ns, found.st_size
        except OSError:
            yield None


def _texts_within(held: Any) -> Iterator[str]:
    if isinstance(held, str):
        yield held
    for inner in held.values() if isinstance(held, dict) else held if isinstance(held, list) else ():
        yield from _texts_within(inner)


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
    return {_provider_name(block["provider"]) for block in blocks if isinstance(block, dict) and block.get("provider")} - {"auto", "custom"}


def _same(a: str, b: str) -> bool:
    from utils import same_base_url_origin

    return all(_PLAIN.fullmatch(url.strip()) for url in (a, b)) and same_base_url_origin(a, b)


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
    if not (stock := builtin_pool_address(name)) or not _PLAIN.fullmatch(url.strip()):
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
    for section, value in _expanded_config(home).items():
        if section not in (*but, "mcp_servers"):
            yield from (found._replace(default=section == "model") for found in _in_block(section, value))


def _expanded_config(home: Path) -> dict:
    # MUTATION: read the file as it is written (``_yaml``) and "the provider's own address by a name" is refused.
    try:
        return configuration_of(home)
    except Exception:
        # MUTATION: answer ``{}`` and "a setup that broke" is asked at its last address with the shared key.
        from hermes_cli.config_store import ConfigLayer, ConfigStore, OnReadError

        return ConfigStore.for_home(home).read(ConfigLayer.EFFECTIVE, on_error=OnReadError.RECOVER)  # as upstream's readers do


def _in_env(home: Path, variables: dict[str, tuple[str, ...]]) -> Iterator[_Address]:
    for variable, value in _secrets(home).items():
        if value and variable in variables:
            yield _Address(value, variables[variable], frozenset())


def _known_addresses(home: Path) -> Iterator[_Address]:
    """Every address one of the homes has, one beside its key in auth.json too."""
    from agent.credential_persistence import is_borrowed_credential_source
    from agent_runtime.upstream_doors import load_auth_store
    from hermes_cli.auth import PROVIDER_REGISTRY

    store = load_auth_store(home / "auth.json")
    for name, held in ((name, held) for section in ("credential_pool", "providers") for name, held in (store.get(section) or {}).items()):
        # A row that only notes where a key was read (an .env) has its address from there.
        # MUTATION: leave the rows out and "an address beside its key in auth.json" is refused.
        yield from _in_block(name, [row for row in (held if isinstance(held, list) else [held])
                                    if isinstance(row, dict) and not is_borrowed_credential_source(row.get("source"), name)])

    yield from _in_config(home)
    yield from _in_env(home, {**_OWN_ENV, **{p.base_url_env_var: (_provider_name(p.id),) for p in PROVIDER_REGISTRY.values() if p.base_url_env_var}})


def _named(key: str, block: dict[str, Any]) -> tuple[str, ...]:
    named = str(block.get("provider") or block.get("name") or key)
    return tuple({_provider_name(named), *(("openai-api",) if named.strip().lower() == "openai" else ())} - {"", "auto", "custom"})


def _addresses_in(block: dict[Any, Any]) -> list[str]:
    return [v.strip() for k, v in block.items() if isinstance(v, str) and v.strip() and _AN_ADDRESS.search(str(k)) and ("://" in v or k == "base_url")]


def _in_block(key: str, block: Any) -> Iterator[_Address]:
    if isinstance(block, list):
        for entry in block:
            yield from _in_block(key, entry)
    if not isinstance(block, dict):
        return
    texts = {str(k): v for k, v in block.items() if isinstance(v, str) and v.strip()}
    providers = _named(key, texts)
    variables = frozenset(texts[k] for k in ("key_env", "api_key_env") if k in texts) | {
        found for text in texts.values() for found in _A_VARIABLE.findall(text)}
    yield from (_Address(url, providers, variables, texts.get("api_key", "").strip()) for url in _addresses_in(block))
    for inner, value in block.items():
        yield from _in_block(str(inner), value)
