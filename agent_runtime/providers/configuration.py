"""Read shared provider definitions without changing profile configuration."""
from agent_runtime.providers.credentials import bound_provider_home
from agent_runtime.runtime_config import configuration_at

__layer__ = "stores"
_CONNECTION_KEYS = ("providers", "custom_providers", "model_catalog")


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
