"""Local serve lifetime. Recovery coordinates discovery and operator restart."""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS = {
    "recover_serve": "agent_runtime.serve.lifecycle.serve_lifecycle.recovery",
    "registration_lock": "agent_runtime.serve.lifecycle.serve_lifecycle.registration",
    "remove_observed_registration": "agent_runtime.serve.lifecycle.serve_lifecycle.registration",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
