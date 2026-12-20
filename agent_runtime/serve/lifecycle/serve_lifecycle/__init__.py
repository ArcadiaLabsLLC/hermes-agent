"""Local serve lifetime. Recovery coordinates discovery and operator restart.

- ``recovery``: reconciles one runtime root and, on request, drains and restarts or stops its authenticated serve,
  confirming the old one exited.
"""


from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS = {
    "recover_serve": "agent_runtime.serve.lifecycle.serve_lifecycle.recovery",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
