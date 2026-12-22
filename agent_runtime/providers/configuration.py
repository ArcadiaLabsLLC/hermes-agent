"""Read shared provider definitions without changing profile configuration."""
import os
from pathlib import Path

from agent_runtime.providers.credentials import bound_provider_home

__layer__ = "stores"
_CONNECTION_KEYS = ("providers", "custom_providers", "model_catalog")


def configuration_at(home: Path) -> dict:
    """*home*'s effective config, ``${VAR}`` expanded against *home*'s own secrets: upstream's
    ``ConfigStore.for_home`` read, fail-closed. The store binds *home*'s scope without hydrating its
    external secret sources (``hydrate_secrets=False``), so they are hydrated first: a provider key an
    owner home takes from a source still expands here."""
    from hermes_cli.config_store import ConfigLayer, ConfigStore, OnReadError
    from hermes_cli.env_loader import hydrate_profile_secret_sources

    hydrate_profile_secret_sources(home)
    return ConfigStore.for_home(home).read(ConfigLayer.EFFECTIVE, on_error=OnReadError.RAISE)


def filled_from_the_install(profile_home, live: dict) -> dict:
    """*live*, the current config of the agent's profile at *profile_home*, with the model and the provider entries it
    does not name itself taken from the install's: what a chat on the session authority resolves from. Unchanged for
    the install's own profile and outside the launcher."""
    from agent_runtime.install_roots import launcher_spawned
    from hermes_constants import get_process_hermes_home

    install = Path(get_process_hermes_home()).resolve()
    if not launcher_spawned(os.environ) or Path(str(profile_home)).resolve() == install:
        return live
    shared, filled = configuration_at(install), dict(live)
    if not filled.get("model") and shared.get("model"):
        filled["model"] = shared["model"]
    if shared.get("providers"):
        filled["providers"] = {**shared["providers"], **(filled.get("providers") or {})}
    if shared.get("custom_providers"):
        own = filled.get("custom_providers") or []
        named = {entry.get("name") for entry in own if isinstance(entry, dict)}
        filled["custom_providers"] = [*own, *(entry for entry in shared["custom_providers"]
                                              if isinstance(entry, dict) and entry.get("name") not in named)]
    return filled


def provider_configuration(profile: dict) -> dict:
    """The provider read view of *profile* (``load_config()``'s copy): the bound owner's provider
    definitions over it, then a bundled install's shipped switches (``providers.qwen-oauth.enabled``,
    ...), so the runtime resolver's ``load_config()`` readers see them as ``load_config_readonly``
    readers do. A read view only: the writer's ``load_config()`` stays the file's own.

    A profile that names no model follows the bound owner's (the runtime default the model cascade falls to),
    so it reads that model's endpoint too: a ``custom`` sign-in's ``base_url`` lives in the owner's ``model:``
    block, and a shipped agent's profile (``base``) holds none of its own."""
    from agent_runtime.install_roots import with_install_switches
    from hermes_constants import get_hermes_home

    owner = bound_provider_home()
    if owner is not None and owner != get_hermes_home().resolve():
        shared = configuration_at(owner)
        follows = not profile.get("model")
        profile = {key: value for key, value in profile.items() if key not in _CONNECTION_KEYS}
        profile.update({key: shared[key] for key in _CONNECTION_KEYS if key in shared})
        if follows and shared.get("model"):
            profile["model"] = shared["model"]
    return with_install_switches(profile, cache=False)
