"""Read shared provider definitions without changing profile configuration."""
from agent_runtime.providers.credentials import bound_provider_home
from agent_runtime.runtime_config import configuration_at, filled_from_the_install

__layer__ = "stores"


def provider_configuration(profile: dict) -> dict:
    """The provider read view of *profile* (``load_config()``'s copy): the bound owner's provider
    definitions over it, then a bundled install's shipped switches (``providers.qwen-oauth.enabled``,
    ...), so the runtime resolver's ``load_config()`` readers see them as ``load_config_readonly``
    readers do. A read view only: the writer's ``load_config()`` stays the file's own.

    A profile that names no model follows the bound owner's (the runtime default the model cascade falls to),
    so it reads that model's endpoint too: a ``custom`` sign-in's ``base_url`` lives in the owner's ``model:``
    block, and a shipped agent's profile (``base``) holds none of its own."""
    from agent_runtime.install_roots import install_homes, with_install_switches
    from hermes_constants import get_default_hermes_root, get_hermes_home

    homes = install_homes(get_default_hermes_root())
    if bound_provider_home() is not None and homes != (get_hermes_home().resolve(),):
        profile = filled_from_the_install(homes, profile)
    return with_install_switches(profile, cache=False)
