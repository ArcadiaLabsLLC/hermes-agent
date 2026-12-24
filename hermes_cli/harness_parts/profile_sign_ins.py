"""``hermes auth list`` and ``remove`` in a named profile: whose each sign-in or key is.

A profile without rows of its own for a provider reads the main store's. ``list`` says which is which under upstream's
own list; ``remove`` of a borrowed row removes nothing and names the command that does, since only the main store can.
Every other action, and the main profile, is upstream's ``hermes_cli.auth_commands`` alone.
"""

from __future__ import annotations

from hermes_cli import auth, auth_commands

__all__ = ["auth_command"]

_WORDS = {"own": "this profile's own", "main": "from the main sign-ins"}


def auth_command(args) -> None:
    action = getattr(args, "auth_action", "")
    in_profile = auth._global_auth_file_path() is not None
    if in_profile and action == "remove":
        _refuse_borrowed(args)
    auth_commands.auth_command(args)
    if in_profile and action == "list":
        _say_whose(auth_commands._typed_provider(getattr(args, "provider", "") or "", listed=True))


def _rows(store: dict, provider: str) -> list[dict]:
    rows = (store.get("credential_pool") or {}).get(provider)
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _owner(provider: str, entry_id: str) -> str:
    """``own`` when the profile's store holds the row, ``main`` when only the main store does, else ""."""
    for owner, store in (("own", auth._load_auth_store()), ("main", auth._load_global_auth_store())):
        if any(row.get("id") == entry_id for row in _rows(store, provider)):
            return owner
    return ""


def _refuse_borrowed(args) -> None:
    provider = auth_commands._typed_provider(getattr(args, "provider", ""), listed=True)
    target = getattr(args, "target", None)
    index, matched, _error = auth_commands.load_pool(provider).resolve_target(
        getattr(args, "index", None) if target is None else target)
    if matched is not None and _owner(provider, matched.id) == "main":
        raise SystemExit(
            f"Nothing was removed: {provider} credential #{index} ({matched.label}) is one of the main sign-ins, which "
            f"this profile borrows. Remove it there: hermes -p default auth remove {provider} {matched.id}")


def _say_whose(provider: str) -> None:
    providers = [provider] if provider else sorted(auth.read_credential_pool())
    lines = [f"  {name} #{index} ({entry.label}): {_WORDS[owner]}" for name in providers
             for index, entry in enumerate(auth_commands.load_pool(name).entries(), start=1)
             if (owner := _owner(name, entry.id))]
    if lines:
        print("\n".join(["Whose they are:", *lines]))
