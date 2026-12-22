"""Fork-owned child contracts and the single gateway registration point."""
from functools import partial

from agent_runtime.subagents import LIVE_OPERATIONS as OPERATIONS, ERROR_CODES, SubagentError

__layer__ = "lanes"


def declare_contracts():
    from tui_gateway.contracts import registry
    from tui_gateway.contracts.base import Result
    from tui_gateway.contracts.common import SessionParams
    from tui_gateway.contracts.profiles_vault_complete_foreign_subagents import SubagentSnapshot

    class SubagentReadParams(SessionParams):
        owner_scope: str
        worker_generation: str
        expected_generation: str | None = None
        child_ref: str | None = None

    class SubagentCommandParams(SubagentReadParams):
        request_id: str

    class SubagentSteerParams(SubagentCommandParams):
        text: str

    class SpawningParams(SubagentReadParams):
        host_ref: str | None = None
        paused: bool | None = None
        host_kind: str | None = None

    class OwnedSubagentSnapshot(SubagentSnapshot):
        child_ref: str | None
        controllable: bool
        skills_lent: list[str] = []

    class ChildObservation(Result):
        version: int
        generation: str
        observed_at: float

    class ChildCapabilities(ChildObservation):
        operations: list[str]
        tail_bytes: int

    class ChildRoster(ChildObservation):
        children: list[OwnedSubagentSnapshot]
        truncated: bool

    class ChildTail(ChildObservation):
        child_ref: str
        subagent_id: str
        available: bool
        text: str
        truncated: bool

    class ChildCapabilitiesResult(Result):
        data: ChildCapabilities

    class ChildRosterResult(Result):
        data: ChildRoster

    class ChildTailResult(Result):
        data: ChildTail

    class ChildCommand(ChildObservation):
        child_ref: str
        subagent_id: str | None
        request_id: str
        operation: str | None
        status: str
        missed_steer: bool | None

    class ChildCommandResult(Result):
        data: ChildCommand

    class Spawning(ChildObservation):
        scope: str
        host_kind: str
        host_ref: str
        paused: bool

    class SpawningResult(Result):
        data: Spawning

    results = {"capabilities": ChildCapabilitiesResult, "list": ChildRosterResult, "tail": ChildTailResult,
               "steer": ChildCommandResult, "stop": ChildCommandResult, "receipt": ChildCommandResult,
               "spawning": SpawningResult, "spawning.set": SpawningResult}

    for operation in OPERATIONS:
        name = "eternia.subagents." + operation
        if name not in registry.METHODS:
            params = SubagentCommandParams if operation in ("steer", "stop", "receipt") else SubagentReadParams
            if operation == "steer":
                params = SubagentSteerParams
            if operation in ("spawning", "spawning.set"):
                params = SpawningParams
            registry.method(name, params=params, result=results[operation])


def inspect(operation, rid, params):
    from agent_runtime.subagents import inspect_native
    try:
        data = inspect_native(operation, params)
        return {"jsonrpc": "2.0", "id": rid, "result": {"data": data}}
    except SubagentError as exc:
        return {"jsonrpc": "2.0", "id": rid, "error": {
            "code": ERROR_CODES[exc.reason], "message": "Subagent inspection refused.", "data": {"reason": exc.reason}}}


def register(server, *, contracts: bool) -> None:
    """Installed by the serve's gateway wiring, which hands in whether the profile reads pydantic's
    contract registry (``contracts``): this feature never reaches up into the serve's switch."""
    if contracts:
        declare_contracts()
    for operation in OPERATIONS:
        server.register_method("eternia.subagents." + operation, server._profile_scoped(partial(inspect, operation)))
