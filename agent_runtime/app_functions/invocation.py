"""Runtime-owned placement identity for app-function results; never model input."""
from contextlib import contextmanager
from contextvars import ContextVar

__layer__ = "models"

_current = ContextVar("launcher_invocation", default=None)


def current_invocation():
    return _current.get()


@contextmanager
def launcher_invocation(channel, session_id, turn_id, *, client_scope=None, origin=None,
                        persona_instance_id=None, profile=None):
    """Keep local tool context separate from verified operator placement evidence."""
    value = None
    if session_id and turn_id:
        value = {"channel": channel, "session_id": session_id, "turn_id": turn_id}
        if (channel == "operator" and origin and all(origin.get(k) == v for k, v in value.items())
                and all(origin.get(k) for k in ("install_id", "turn_request_id", "client_scope"))):
            value.update({k: origin[k] for k in ("install_id", "turn_request_id", "client_scope")})
        for key, item in (("client_scope", value.get("client_scope", client_scope)),
                          ("persona_instance_id", persona_instance_id),
                          ("profile", profile)):
            if item is not None:
                value[key] = item
    token = _current.set(value)
    try:
        yield
    finally:
        _current.reset(token)
