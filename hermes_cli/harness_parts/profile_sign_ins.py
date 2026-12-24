"""``hermes auth list`` and ``remove``, and the menu of a bare ``hermes auth``, in a named profile: whose each sign-in or key is.

A profile without rows of its own for a provider reads the main store's. ``list`` says which is which under upstream's
own list; ``remove`` of a borrowed row removes nothing and names the command that does, since only the main store can.
The menu's remove asks the same. Every other action, and the main profile, is upstream's ``hermes_cli.auth_commands`` alone.
"""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from pathlib import Path

from agent.credential_pool import load_pool
from agent_runtime.providers import provider_credential_file
from agent_runtime.upstream_doors import load_auth_store, normalize_provider
from hermes_cli import auth_commands
from hermes_cli.auth import read_credential_pool
from hermes_constants import get_default_hermes_root, get_hermes_home

__layer__ = "lanes"
__all__ = ["auth_command"]

_OWN, _MAIN = "this profile's own", "from the main sign-ins"


def auth_command(args) -> None:
    action = getattr(args, "auth_action", "")
    own, main = (provider_credential_file("auth.json", home) for home in (get_hermes_home(), get_default_hermes_root()))
    stores = () if own.resolve() == main.resolve() else ((_OWN, own), (_MAIN, main))
    if stores and action == "remove":
        _refuse_borrowed(args, stores)
    with _menu_asks_whose(stores) if stores and not action else nullcontext():
        auth_commands.auth_command(args)
    if stores and action == "list":
        _say_store_words(_pool_name(getattr(args, "provider", "")), stores)


@contextmanager
def _menu_asks_whose(stores):
    """Upstream's menu removes through its module's ``auth_remove_command``: for this one command it checks first."""
    remove = auth_commands.auth_remove_command

    def checked(args) -> None:
        _refuse_borrowed(args, stores)
        remove(args)

    # MUTATION: leave the menu upstream's and the test of the list and remove reads "Removed" for a row that comes back.
    auth_commands.auth_remove_command = checked
    try:
        yield
    finally:
        auth_commands.auth_remove_command = remove


def _pool_name(typed: str | None) -> str:
    """The pool ``hermes auth`` means by what was typed: a listed one by its own name, else the provider's."""
    name = (typed or "").strip().lower()
    return name if name in read_credential_pool() else normalize_provider(name) if name else ""


def _store_words(provider: str, entry_id: str, stores: tuple[tuple[str, Path], ...]) -> str:
    """The first of ``stores`` that holds the row, in words; "" when none does."""
    for words, file in stores:
        rows = (load_auth_store(file).get("credential_pool") or {}).get(provider)
        if any(isinstance(row, dict) and row.get("id") == entry_id for row in rows or ()):
            return words
    return ""


def _refuse_borrowed(args, stores) -> None:
    provider = _pool_name(getattr(args, "provider", ""))
    target = getattr(args, "target", None)
    index, matched, _error = load_pool(provider).resolve_target(getattr(args, "index", None) if target is None else target)
    if matched is not None and _store_words(provider, matched.id, stores) == _MAIN:
        raise SystemExit(
            f"Nothing was removed: {provider} credential #{index} ({matched.label}) is one of the main sign-ins, which "
            f"this profile borrows. Remove it there: hermes -p default auth remove {provider} {matched.id}")


def _say_store_words(provider: str, stores) -> None:
    lines = [f"  {name} #{index} ({entry.label}): {words}"
             for name in ([provider] if provider else sorted(read_credential_pool()))
             for index, entry in enumerate(load_pool(name).entries(), start=1)
             if (words := _store_words(name, entry.id, stores))]
    if lines:
        print("\n".join(["Whose they are:", *lines]))
