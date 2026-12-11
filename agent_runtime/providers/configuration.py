"""Read shared provider definitions without changing profile configuration."""
from pathlib import Path

from agent_runtime.providers.credentials import bound_provider_home

__layer__ = "stores"
_CONNECTION_KEYS = ("providers", "custom_providers", "model_catalog")


def configuration_at(home: Path) -> dict:
    from agent.secret_scope import build_profile_secret_scope, reset_secret_scope, set_secret_scope
    from hermes_cli.config_effective import load_user_config_effective
    from hermes_cli.env_loader import hydrate_profile_secret_sources
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    home_token = set_hermes_home_override(home)
    secret_token = None
    try:
        hydrate_profile_secret_sources(home)
        secret_token = set_secret_scope(build_profile_secret_scope(home), profile_home=str(home))
        return load_user_config_effective(home / "config.yaml", fail_closed=True)
    finally:
        if secret_token is not None:
            reset_secret_scope(secret_token)
        reset_hermes_home_override(home_token)


def provider_configuration(profile: dict) -> dict:
    """The provider read view of *profile* (``load_config()``'s copy): the bound owner's provider
    definitions over it, then a bundled install's shipped switches (``providers.qwen-oauth.enabled``,
    ...), so the runtime resolver's ``load_config()`` readers see them as ``load_config_readonly``
    readers do. A read view only: the writer's ``load_config()`` stays the file's own."""
    from hermes_cli.config_switches import with_install_switches
    from hermes_constants import get_hermes_home

    owner = bound_provider_home()
    if owner is not None and owner != get_hermes_home().resolve():
        shared = configuration_at(owner)
        profile = {key: value for key, value in profile.items() if key not in _CONNECTION_KEYS}
        profile.update({key: shared[key] for key in _CONNECTION_KEYS if key in shared})
    return with_install_switches(profile, cache=False)
