"""``runtime.persona.instance.list`` / ``runtime.persona.list`` / ``runtime.workspace.list`` /
``runtime.realm.list`` — the frame's lists, each its own call.

Eternia reads each fact with one call instead of the whole snapshot frame (owner
2026-12-03: "make sure we are doing rpc too not reading from the big frame"). Each
answer is built by the SAME domain function the frame's section calls, so a call
and the frame carry equal rows:

========================== ===================================== ==========================================
method                     result                                builder
========================== ===================================== ==========================================
runtime.persona.instance   ``{persona_instances: [row]}`` — the  ``persona_assignments.roster.
.list                      frame's ``persona_instances`` values  read_persona_instance_rows``
                           in order
runtime.persona.list       ``{agents, available_personas}``      ``persona_templates.listing.
                                                                 read_persona_list``
runtime.workspace.list     ``{workspaces, active_workspace_id}`` ``store.listing.read_workspace_list``
runtime.realm.list         ``{realms, active_realm_id,           ``store.listing.read_realm_list``
                           default_realm_id}``
========================== ===================================== ==========================================

Tier ``read``, no params (any is refused ``invalid_params``), answered on the read
lane; read-only (``runtime.persona.list`` admits new local profiles first, as a frame
build does). A failed read is ``handler_failed`` with ``error_class`` only. This module
imports nothing under ``agent_runtime.snapshot`` (plan
``docs/agent-runtime-harness/planned/hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.call_authorization import TIER_READ
from agent_runtime.serve_rpc.protocol import (
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    RpcContext,
    defer_read,
    err,
    ok,
)
from agent_runtime.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = [
    "_runtime_persona_instance_list",
    "_runtime_persona_list",
    "_runtime_realm_list",
    "_runtime_workspace_list",
]


def _list_read(rid: Any, params: dict, context: RpcContext | None, method_name: str, read: Callable[[], dict]) -> dict:
    if params:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.", {"reason": "invalid_params"})

    def answer() -> dict:
        from agent_runtime.resolution import runtime_resolution_scope
        from agent_runtime.serde import to_jsonable

        try:
            with runtime_resolution_scope():
                result = read()
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(
                rid,
                ERR_HANDLER_FAILED,
                f"{method_name} failed",
                {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__},
            )
        return ok(rid, to_jsonable(result))

    return defer_read(rid, method_name, context, answer)


@method("runtime.persona.instance.list", tier=TIER_READ)
def _runtime_persona_instance_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every agent instance the roster offers, as the frame's ``persona_instances`` rows."""

    def read() -> dict:
        from agent_runtime.persona_assignments.roster import read_persona_instance_rows

        return {"persona_instances": read_persona_instance_rows()}

    return _list_read(rid, params, context, "runtime.persona.instance.list", read)


@method("runtime.persona.list", tier=TIER_READ)
def _runtime_persona_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The agent templates with readiness, as the frame's ``agents`` and ``available_personas``."""

    def read() -> dict:
        from agent_runtime.persona_templates.listing import read_persona_list

        return read_persona_list()

    return _list_read(rid, params, context, "runtime.persona.list", read)


@method("runtime.workspace.list", tier=TIER_READ)
def _runtime_workspace_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every workspace (archived too) and the active one, as the frame carries them."""

    def read() -> dict:
        from agent_runtime.store.listing import read_workspace_list

        return read_workspace_list()

    return _list_read(rid, params, context, "runtime.workspace.list", read)


@method("runtime.realm.list", tier=TIER_READ)
def _runtime_realm_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every realm (archived too), the active one and the default one, as the frame carries them."""

    def read() -> dict:
        from agent_runtime.store.listing import read_realm_list

        return read_realm_list()

    return _list_read(rid, params, context, "runtime.realm.list", read)
