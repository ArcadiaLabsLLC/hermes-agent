"""JSON-RPC registration for ``runtime.local_llama.*``; the manager binding is ``binding.py``.

Two handler tables, one per surface: :data:`LIFECYCLE` (the router and its models, read or
queued as a manager operation) and :data:`SETUP` (installing and choosing a llama.cpp build).
Each row is ``suffix -> (tier, fields, handler)``; a handler takes the manager and the checked
params. No method has logic of its own.
"""
from __future__ import annotations

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ

from agent_runtime.providers.local_llama.binding import get_manager
from agent_runtime.providers.local_llama.config import OPERATION_GUARDS, LocalLlamaError, identifier
from agent_runtime.providers.local_llama.manager import _OPERATION_FIELDS

__layer__ = "lanes"


def _submit(operation):
    return lambda manager, params: manager.submit(operation, params)


def _setup_submit(kind):
    return lambda manager, params: manager.setup.submit(kind, params)


def _cancel(manager, params):
    identifier(params.get("request_id"), "request_id")
    return manager.setup.cancel(params.get("operation_id"), params.get("request_id"))


#: The router lifecycle: reads answer at once, every other verb is a queued manager operation
#: (the manager checks its own fields).
LIFECYCLE = {
    "status": (TIER_READ, lambda m, p: m.status(operation_id=p.get("operation_id"), request_id=p.get("request_id"))),
    "config.get": (TIER_CONSOLE, lambda m, p: m.config_get()),
    "logs.get": (TIER_CONSOLE, lambda m, p: m.logs_get(cursor=p.get("cursor"), limit=p.get("limit", 100))),
    **{verb: (TIER_CONSOLE, _submit(verb)) for verb in ("config.set", "catalog.scan", "start", "stop", "load", "unload")},
}

GUARDS = set(OPERATION_GUARDS)

#: Setup: the fields each verb accepts (anything else is refused) and its handler.
SETUP = {
    "setup.capabilities": (TIER_READ, set(), lambda m, p: m.setup.capabilities()),
    "setup.status": (TIER_CONSOLE, {"request_id", "operation_id"}, lambda m, p: m.setup.status(**p)),
    "installations.detect": (TIER_CONSOLE, set(), lambda m, p: m.setup.detect()),
    "installations.validate": (TIER_CONSOLE, {"executable_path"}, lambda m, p: m.setup.validate(p.get("executable_path"))),
    "host_paths.validate": (TIER_CONSOLE, {"path", "purpose"}, lambda m, p: m.setup.paths(p.get("path"), p.get("purpose"))),
    "hardware.get": (TIER_CONSOLE, set(), lambda m, p: m.setup.hardware()),
    "releases.list": (TIER_CONSOLE, set(), lambda m, p: m.setup.releases()),
    # ``destination_parent``: accepted and ignored (PM installs into its store) until the
    # launcher stops sending it; then it leaves this set.
    "installation.plan": (TIER_CONSOLE, {"tag", "release_id", "variant_id", "destination_parent"},
                          lambda m, p: m.setup.plan(p)),
    "installation.apply": (TIER_CONSOLE, GUARDS | {"plan_id", "plan_revision", "acknowledged_warning_ids"},
                           _setup_submit("install")),
    "installations.activate": (TIER_CONSOLE, GUARDS | {"installation_id", "validation_token", "expect_inventory_revision"},
                               _setup_submit("activate")),
    "operations.cancel": (TIER_CONSOLE, {"request_id", "operation_id"}, _cancel),
}

#: The keys each ``runtime.local_llama.*`` verb takes, for the manifest's ``params`` block: the setup
#: verbs and the queued operations refuse any other key, so they publish theirs (and the serve hands a
#: paired device's account scope to none of them).
METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.local_llama.status": ("operation_id", "request_id"),
    "runtime.local_llama.config.get": (),
    "runtime.local_llama.logs.get": ("cursor", "limit"),
    **{"runtime.local_llama." + verb: tuple(sorted(OPERATION_GUARDS + fields))
       for verb, fields in _OPERATION_FIELDS.items()},
    **{"runtime.local_llama." + suffix: tuple(sorted(fields)) for suffix, (_tier, fields, _handler) in SETUP.items()},
}


def _setup(operation, params):
    _tier, fields, handler = SETUP[operation]
    if not isinstance(params, dict) or set(params) - fields:
        raise LocalLlamaError("invalid_parameter", "Unknown setup parameters")
    return handler(get_manager(), params)


def _lifecycle(operation, params):
    return LIFECYCLE[operation][1](get_manager(), params)


def register(method, ok, err):
    verbs = [(suffix, tier, _lifecycle) for suffix, (tier, _handler) in LIFECYCLE.items()]
    verbs += [(suffix, tier, _setup) for suffix, (tier, _fields, _handler) in SETUP.items()]
    for suffix, tier, dispatch in verbs:
        def handler(rid, params, context, operation=suffix, dispatch=dispatch):
            try:
                return ok(rid, dispatch(operation, params))
            except LocalLlamaError as exc:
                return err(rid, exc.code, str(exc), {"reason": exc.reason, **exc.details})
            except (OSError, ValueError, TypeError, KeyError):
                if dispatch is _lifecycle:
                    raise
                return err(rid, -32000, "Setup could not complete; check the host path and connection", {"reason": "setup_unavailable"})
        method("runtime.local_llama." + suffix, tier=tier)(handler)
