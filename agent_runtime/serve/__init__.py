"""The serve: the long-running Hermes process Eternia talks to (fork feature ``serve``): its socket, its named calls and pushes, who may call what, which serves are running and its stream to subscribers.

The door of the fork feature ``serve``: upstream code and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door. Its part folders:

- ``registry/``: which serves run on this root, who started them, their secret and boot timeline.
- ``lifecycle/``: reconciles one local runtime root and reports the authenticated boot or replaces it on request (``serve_lifecycle/``).

Modules still directly under this folder:

==============  ======  ==========================================================================
module          layer   job
==============  ======  ==========================================================================
list_changes    lanes   ``runtime.lists.changed``: tells a subscribed Eternia which list moved
                        (workspaces, realms, an agent's placement, a new chat), so it re-reads
                        only that list instead of waiting for the snapshot frame
instance_push   lanes   ``runtime.persona.instance.changed``: pushes an agent's working state to the
                        connections watching its workspace when it moves
==============  ======  ==========================================================================

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "another_serve_is_live": "agent_runtime.serve.registry.serve_registry",
    "boot_starter_pid": "agent_runtime.serve.registry.serve_starter",
    "boot_timeline": "agent_runtime.serve.registry.boot_timeline",
    "BootTimeline": "agent_runtime.serve.registry.boot_timeline",
    "CLASSIFICATION_LIVE": "agent_runtime.serve.registry.serve_registry",
    "CLASSIFICATION_STALE_DEAD_PID": "agent_runtime.serve.registry.serve_registry",
    "CLASSIFICATION_STALE_RECYCLED_PID": "agent_runtime.serve.registry.serve_registry",
    "CLASSIFICATION_UNKNOWN": "agent_runtime.serve.registry.serve_registry",
    "classify_serve_instance": "agent_runtime.serve.registry.serve_registry",
    "default_process_probe": "agent_runtime.serve.registry.serve_registry",
    "ensure_token": "agent_runtime.serve.registry.serve_auth",
    "list_serve_ended": "agent_runtime.serve.registry.serve_registry",
    "list_serve_instances": "agent_runtime.serve.registry.serve_registry",
    "list_serve_stderr_logs": "agent_runtime.serve.registry.serve_registry",
    "ListKind": "agent_runtime.serve.list_changes",
    "open_serve_stderr_log": "agent_runtime.serve.registry.serve_registry",
    "ProcessProbe": "agent_runtime.serve.registry.serve_registry",
    "prune_serve_ended": "agent_runtime.serve.registry.serve_registry",
    "prune_stale_serve_instances": "agent_runtime.serve.registry.serve_registry",
    "publish_instance_change": "agent_runtime.serve.instance_push",
    "publish_list_change": "agent_runtime.serve.list_changes",
    "read_serve_ended": "agent_runtime.serve.registry.serve_registry",
    "read_token": "agent_runtime.serve.registry.serve_auth",
    "recover_serve": "agent_runtime.serve.lifecycle.serve_lifecycle.recovery",
    "register_serve_instance": "agent_runtime.serve.registry.serve_registry",
    "serve_auth": "agent_runtime.serve.registry.serve_auth",
    "serve_auth_token_path": "agent_runtime.serve.registry.serve_auth",
    "serve_ended_path": "agent_runtime.serve.registry.serve_registry",
    "SERVE_ENDED_RETENTION": "agent_runtime.serve.registry.serve_registry",
    "SERVE_ENDED_SUFFIX": "agent_runtime.serve.registry.serve_registry",
    "serve_instance_path": "agent_runtime.serve.registry.serve_registry",
    "serve_instances_dir": "agent_runtime.serve.registry.serve_registry",
    "serve_registry": "agent_runtime.serve.registry.serve_registry",
    "SERVE_REGISTRY_PRUNED_EVENT": "agent_runtime.serve.registry.serve_registry",
    "serve_starter": "agent_runtime.serve.registry.serve_starter",
    "SERVE_STDERR_HEADER_PREFIX": "agent_runtime.serve.registry.serve_registry",
    "serve_stderr_log_path": "agent_runtime.serve.registry.serve_registry",
    "SERVE_STDERR_SUFFIX": "agent_runtime.serve.registry.serve_registry",
    "unregister_serve_instance": "agent_runtime.serve.registry.serve_registry",
    "verify": "agent_runtime.serve.registry.serve_auth",
    "write_serve_ended": "agent_runtime.serve.registry.serve_registry",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
