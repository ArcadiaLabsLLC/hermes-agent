"""Makes or removes a namespace: probe, list, reset, delete, move and seed, and the guard on another profile's config.

The door of the fork feature ``namespace-admin``: the CLI, the serve and every other fork feature import only the names
in ``__all__``; the modules here import one another, never this door. Where a namespace lives and its manifest stay in
``install-roots``, below. Its modules:

- ``namespace_admin``: the ``hermes namespace probe | list | reset | delete | move`` verbs.
- ``namespace_config_guard``: on a bundled install, an agent's file tools never write a config that steers another
  profile.
- ``namespace_seed/``: ``hermes namespace seed`` (Developer Edition only): the plan and copy, hired instances
  and shipped agents.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "instances": "agent_runtime.namespace_admin.namespace_seed.instances",
    "namespace_admin": "agent_runtime.namespace_admin.namespace_admin",
    "namespace_config_guard": "agent_runtime.namespace_admin.namespace_config_guard",
    "namespace_config_write_refusal": "agent_runtime.namespace_admin.namespace_config_guard",
    "namespace_roots": "agent_runtime.namespace_admin.namespace_config_guard",
    "namespace_seed": "agent_runtime.namespace_admin.namespace_seed",
    "NO_SEPARATE_SERVE": "agent_runtime.namespace_admin.namespace_admin",
    "nobody_in": "agent_runtime.namespace_admin.namespace_admin",
    "probe_namespace": "agent_runtime.namespace_admin.namespace_admin",
    "protected_reason": "agent_runtime.namespace_admin.namespace_config_guard",
    "ServeEvidence": "agent_runtime.namespace_admin.namespace_admin",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
