"""What a ``runtime.discussion.*`` call does, behind the door: the serve's methods check, call this and shape.

``execute`` routes one operation to the service; ``subscription`` says what one ``subscribe`` call watches; the
serve owns the change feed and registers the watch itself (``agent_runtime/serve/rpc/serve_rpc/discussion.py``)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .contract import contract_descriptor, validate_params
from .definition_rpc import execute_definition
from .run_rpc import execute_run
from .run_values import digest
from .service import DiscussionService

__layer__ = "lanes"


_CONTEXT_READS = {
    "capabilities": lambda s, p: {**contract_descriptor(), "accepting": s.accepting,
        "install_id": s.context.install_id, "execution_identity_guard": True},
    "workspaces": lambda s, p: {"workspaces": s.context.workspaces(), "install_id": s.context.install_id},
    "roster": lambda s, p: {"agents": s.context.roster(
        p["workspace_id"], purpose=p["purpose"], claimed=s.runs.claimed_instances() if p["purpose"] == "table" else set()), "install_id": s.context.install_id},
}


def execute(service: DiscussionService, operation: str, raw: Any, *, actor_id: str,
            account_access: bool = True) -> dict[str, Any]:
    params = validate_params(operation, raw)
    if "workspace_id" in params and operation != "run.list":
        service.context.workspace(params["workspace_id"])
    if operation in _CONTEXT_READS:
        return _CONTEXT_READS[operation](service, params)
    family, action = operation.split(".", 1)
    if family in {"table", "preset"}:
        return execute_definition(service, family, action, params)
    return execute_run(service, action, params, actor_id, account_access=account_access)


def console_actor_id(caller: Any) -> str:
    """The acting console's id: a device's stable credential identity, which survives reconnect. Never a
    self-declared actor or user id from the request's parameters."""
    return "console-" + digest({"kind": caller.kind, "device": caller.device_id})[:24]


@dataclass(frozen=True)
class DiscussionWatch:
    """One ``subscribe`` call: the workspace it watches, which changes it may hear, and the runs live now."""

    workspace_id: str
    accepts: Callable[[Mapping[str, Any]], bool]
    runs: Callable[[], list[dict[str, Any]]]


def subscription(service: DiscussionService, raw: Any, *, account_access: bool) -> DiscussionWatch:
    """Watch one workspace's discussions. ``runs`` answers the runs live now in the shape each later
    ``runtime.discussion.changed`` carries; the serve reads it after registering the watch, so "what is there"
    and "tell me what moves" have no window between them. A run held to an account scope reaches only the
    subscribers ``run.active`` would show it to."""
    params = validate_params("subscribe", raw)
    workspace_id, client_scope = params["workspace_id"], params.get("client_scope")
    service.validate_scope(workspace_id)

    def accepts(facts: Mapping[str, Any]) -> bool:
        scope = facts.get("client_scope")
        return (client_scope is None or scope == client_scope) and (account_access or scope is None)

    return DiscussionWatch(workspace_id, accepts, lambda: service.changes(
        workspace_id, client_scope=client_scope, include_owned=account_access))
