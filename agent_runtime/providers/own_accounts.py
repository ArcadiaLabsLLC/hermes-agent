"""What an agent has of its own to pay with: a key, a sign-in or a named endpoint in its own profile. It comes before the one in
Connections, whole, and when it does not work the agent says so; nobody else's is spent in its place.

What an agent's profile only has a copy of is not its own: the same key or sign-in as one of the install's homes has, or an
endpoint that came along with a copied agent and lacks its key.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

from agent_runtime.providers.provider_entries import ADDRESS, VARIABLES, provider_entries, provider_name

__layer__ = "stores"
__all__ = ["OwnAccounts", "own_accounts"]

_KEY_NAMES = ("key_env", "api_key_env")
_REFERENCE = re.compile(r"\$\{?(\w+)\}?")
_TOKEN_FIELDS = frozenset({"access_token", "refresh_token", "agent_key", "api_key", "accessToken", "refreshToken"})


class OwnAccounts(NamedTuple):
    """*providers*: for which the agent has its own; *variables*: the names of keys it reads in its own ``.env`` for them;
    *signed_in*: those of the providers whose sign-in or key is a row of its own ``auth.json``."""

    providers: frozenset[str] = frozenset()
    variables: frozenset[str] = frozenset()
    signed_in: frozenset[str] = frozenset()

    def without(self, names: Iterable[str]) -> OwnAccounts:
        gone = frozenset(names)
        return OwnAccounts(self.providers - gone, self.variables, self.signed_in - gone) if gone & self.providers else self


class _Setup(NamedTuple):
    """What is read of one home."""

    secrets: dict[str, str]
    tokens: frozenset[str]  # every key and token of its sign-ins, Claude's file included
    entries: list[tuple[str, dict]]


def own_accounts(own: Path, config: dict, homes: Iterable[tuple[Path, dict]]) -> OwnAccounts:
    """What the profile at *own*, with this *config*, has that none of the install's *homes* has."""
    from agent.credential_persistence import is_borrowed_credential_source
    from agent_runtime.upstream_doors import load_auth_store
    from hermes_cli.auth import PROVIDER_REGISTRY

    store = load_auth_store(own / "auth.json")
    mine, others = _read_home(own, config), [_read_home(path, theirs) for path, theirs in homes]
    known = frozenset().union(*(other.tokens for other in others))

    def held(variable: str) -> bool:
        """Whether *variable* is set here, and not to what a home has under it."""
        value = mine.secrets.get(variable, "")
        # MUTATION: leave the comparison out and test_a_copy_of_a_shared_account_is_not_the_agents_own reddens.
        return bool(value) and all(value != other.secrets.get(variable) for other in others)

    names = {provider_name(name) for name, provider in PROVIDER_REGISTRY.items() if any(map(held, provider.api_key_env_vars))}
    names |= {name for variable, name in VARIABLES.items() if held(variable)}
    rows = {provider_name(key) for key, listed in (store.get("credential_pool") or {}).items() for row in listed or ()
            if isinstance(row, dict) and not is_borrowed_credential_source(row.get("source"), key) and _new(row, known)}
    rows |= {provider_name(key) for key, state in (store.get("providers") or {}).items() if _new(state, known)}
    names |= {"anthropic"} if _new(_claude_file(own), known) else set()
    variables: set[str] = set()
    defined = {name for other in others for name, _entry in other.entries} | set(map(provider_name, PROVIDER_REGISTRY))
    for name, entry in mine.entries:
        usable, asked = _has_its_key(entry, mine.secrets)
        # Without any key it is the agent's only where nobody else has one of that name: a copied agent's lacks it.
        if entry.get("enabled") is not False and (usable or usable is None and name not in defined and any(entry.get(key) for key in ADDRESS)):
            names.add(name)
            variables |= asked
    return OwnAccounts(frozenset(names | rows), frozenset(variables), frozenset(rows))


def _read_home(home: Path, config: dict) -> _Setup:
    from agent.secret_scope import build_profile_secret_scope
    from agent_runtime.upstream_doors import load_auth_store
    from hermes_cli.env_loader import hydrate_profile_secret_sources

    hydrate_profile_secret_sources(home)
    store = load_auth_store(home / "auth.json")
    tokens = {*_tokens_in(store.get("credential_pool")), *_tokens_in(store.get("providers")), *_tokens_in(_claude_file(home))}
    return _Setup({name: (value or "").strip() for name, value in build_profile_secret_scope(home).items()}, frozenset(tokens),
                  list(provider_entries(config)))


def _claude_file(home: Path) -> dict:
    from agent_runtime.secret_files import secret_files
    from utils.files import read_json_or_empty

    return read_json_or_empty(secret_files.view(home / ".anthropic_oauth.json"))


def _tokens_in(held: Any) -> Iterator[str]:
    for key, value in held.items() if isinstance(held, dict) else ():
        if key in _TOKEN_FIELDS and isinstance(value, str) and value.strip():
            yield value.strip()
        else:
            yield from _tokens_in(value)
    for row in held if isinstance(held, list) else ():
        yield from _tokens_in(row)


def _new(held: Any, known: frozenset[str]) -> bool:
    """Whether *held* has a token, and none that one of the homes has: a copied sign-in still has one of them."""
    tokens = set(_tokens_in(held))
    return bool(tokens) and not tokens & known


def _has_its_key(entry: dict, secrets: dict[str, str]) -> tuple[bool | None, set[str]]:
    """Whether what *entry* takes its key from is there (``None``: it names no key), and the names it reads."""
    texts = [str(entry.get(key) or "").strip() for key in ("api_key", "key_cmd")]
    named = {name for name in (str(entry.get(key) or "").strip() for key in _KEY_NAMES) if name} | set(_REFERENCE.findall(texts[0]))
    if named:
        return any(secrets.get(name) for name in named), named
    return True if any(texts) else None, set()
