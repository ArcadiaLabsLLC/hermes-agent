"""Local serve lifetime. Recovery coordinates discovery and operator restart.

- ``recovery``: reconciles one runtime root and, on request, drains and restarts or stops its authenticated serve,
  confirming the old one exited.
- ``registration``: the registry folder's lock, and removes a serve's row only if it is still the dead process
  that was observed.
"""


from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS = {
    "recover_serve": "agent_runtime.serve.lifecycle.serve_lifecycle.recovery",
    "registration_lock": "agent_runtime.serve.lifecycle.serve_lifecycle.registration",
    "remove_observed_registration": "agent_runtime.serve.lifecycle.serve_lifecycle.registration",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
