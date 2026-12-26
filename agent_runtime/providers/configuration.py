"""Read shared provider definitions without changing profile configuration."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.providers.homes import (
    _DEFINITIONS, _provider_name, _Shared, bound_home, listed_name, shared_definitions, shared_homes, standing_in)
from agent_runtime.providers.key_addresses import provider_kept

__layer__ = "stores"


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

    owner, shared = bound_home(), shared_homes()
    if owner is not None and (shared or owner != get_hermes_home().resolve()):
        profile = filled_from_the_install(owner, shared, profile)
    return with_install_switches(profile, cache=False)


def filled_from_the_install(install: Path, shared: _Shared | None, live: dict) -> dict:
    """*live*, an agent's profile config, with the provider definitions of the install's homes (*shared*, else *install*
    alone) in place of its own (none whose key is held back, ``key_addresses``), and their default model and fallback
    models where it names none: the ONE rule of the turn's checks (``provider_configuration``) and of the chat's own config
    (``agent_profile_config``), so what is checked is what is asked. A profile may hold an entry of the same name, as a copied agent's does, without its key. A read
    view: nothing is written to the profile."""
    from agent_runtime.runtime_config import configuration_at
    from hermes_cli.fallback_config import get_fallback_chain

    # MUTATION: keep the profile's entries and test_the_installs_provider_is_asked_with_the_installs_key reddens.
    filled = {key: value for key, value in live.items() if key not in _DEFINITIONS}
    configs = {path: configuration_at(path) for path in ([home.path for home in shared.homes] if shared else [install])}
    filled.update(shared_definitions(shared, configs) if shared else {k: v for k, v in configs[install].items() if k in _DEFINITIONS})
    own = shared.own if shared else None
    if isinstance(filled.get("providers"), dict):
        filled["providers"] = {name: entry for name, entry in filled["providers"].items() if not provider_kept(name, own)}
    if isinstance(filled.get("custom_providers"), list):
        filled["custom_providers"] = [entry for entry in filled["custom_providers"] if not provider_kept(listed_name(entry), own)]
    if shared:
        _with_its_own(filled, live, shared)
    model = shared.model if shared else install
    if not filled.get("model") and model and configs[model].get("model"):
        block = configs[model]["model"]
        filled["model"] = standing_in(shared, model, block) if shared else block
    # MUTATION: skip this and test_the_installs_fallback_answers_when_the_first_model_cannot reddens.
    if not get_fallback_chain(live):
        home, listed = (shared.fallbacks or (None, None)) if shared else (None, get_fallback_chain(configs[install]))
        if listed is not None:
            filled.pop("fallback_model", None)
            filled["fallback_providers"] = [dict(standing_in(shared, home, entry) if shared else entry) for entry in listed]
    return filled


def _with_its_own(filled: dict[str, Any], live: dict, shared: _Shared) -> None:
    """Puts the definitions of the providers that the agent has an account of its own for back from *live*, its own config."""
    if isinstance(providers := live.get("providers"), dict):
        own = {name: entry for name, entry in providers.items() if _provider_name(name) in shared.mine.providers}
        filled["providers"] = {**(filled.get("providers") or {}), **own}
    if isinstance(listed := live.get("custom_providers"), list):
        filled["custom_providers"] = [entry for entry in listed if _provider_name(listed_name(entry)) in shared.mine.providers] + (
            filled.get("custom_providers") or [])
