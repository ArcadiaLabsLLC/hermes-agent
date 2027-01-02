"""How a provider and its definitions are named in a config, wherever they are read."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from agent_runtime.vocabulary import read_once

__layer__ = "stores"
__all__ = ["ADDRESS", "VARIABLES", "listed_name", "provider_entries", "provider_name"]

ADDRESS = ("base_url", "baseUrl", "url", "api")
VARIABLES = {"OPENROUTER_API_KEY": "openrouter"}  # upstream's registry leaves this provider out


def provider_name(provider: Any) -> str:
    from hermes_constants import hermes_home_key

    return read_once(("provider's name", hermes_home_key(), str(provider or "")), lambda: _name_of(provider))


def _name_of(provider: Any) -> str:
    from hermes_cli.auth import PROVIDER_REGISTRY
    from hermes_cli.models import normalize_provider
    from providers import list_providers

    name = str(provider or "").strip().lower().replace(" ", "-")
    if name.startswith("custom:") and len(name) > 7:
        return name[7:]
    if name and name not in PROVIDER_REGISTRY:
        name = next((listed.name for listed in list_providers() if name in listed.aliases), None) or normalize_provider(name)
    return known.id if (known := PROVIDER_REGISTRY.get(name)) else name


def listed_name(entry: Any) -> str:
    return str(entry.get("name") or entry.get("base_url") or "") if isinstance(entry, dict) else ""


def provider_entries(config: dict) -> Iterator[tuple[str, dict]]:
    """Each provider definition of *config* under its canonical name, and under the name it is shown by."""
    providers, listed = config.get("providers"), config.get("custom_providers")
    for key, entry in providers.items() if isinstance(providers, dict) else ():
        if isinstance(entry, dict):
            for name in {provider_name(key), provider_name(entry.get("name") or key)}:
                yield name, entry
    for entry in listed if isinstance(listed, list) else ():
        if isinstance(entry, dict):
            yield provider_name(listed_name(entry)), entry
