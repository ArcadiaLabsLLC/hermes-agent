"""The additive Discussion RPC contract. Importing it never initializes a store."""
from __future__ import annotations

from types import MappingProxyType
from typing import Any, Mapping
from .definitions import CAPACITIES, TableStyle, DefinitionError, ParticipantRef, identifier, revision
from .run_values import text
from .room_definition import RoomSpec, ROOM_MEMBER_LIMIT
import json
from .hosted_room_message_intent import MessageResponse

__layer__ = "stores"

CONTRACT_VERSION = 1
PREFIX = "runtime.discussion."
_COMMAND_FIELDS = {
    "respond": ("task_id", "generation", "native_id", "request_id", "result"),
    "send": ("message",), "stop": (), "end": (), "invite": ("participant",),
    "remove": ("member_id",), "answer": ("task_id", "generation", "native_id", "answer"),
    "retry": ("task_id", "generation", "confirm"),
    "abandon": ("task_id", "generation", "native_id", "confirm"),
}
# Each method owns an exact parameter shape; body keys are not accepted by a
# catch-all action endpoint. Explicit fields also drive the compatibility fixture.
# Every method also accepts ``client_scope`` unless it already requires it.
METHODS: Mapping[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = MappingProxyType({
    method: (tier, required, optional if "client_scope" in required else (*optional, "client_scope"))
    for method, (tier, required, optional) in {
        "capabilities": ("read", (), ()),
        "workspaces": ("read", (), ()),
        "roster": ("read", ("workspace_id", "purpose"), ()),
        "table.list": ("read", ("workspace_id",), ("limit", "after")),
        "table.get": ("read", ("workspace_id", "table_id"), ()),
        "table.save": ("console", ("idempotency_key", "workspace_id", "table_id", "expect_revision", "spec"), ()),
        "table.delete": ("console", ("idempotency_key", "workspace_id", "table_id", "expect_revision"), ()),
        "table.load_preset": ("console", ("idempotency_key", "workspace_id", "table_id", "preset_id", "expect_revision", "expect_preset_revision"), ()),
        "table.revert": ("console", ("idempotency_key", "workspace_id", "table_id", "expect_revision"), ()),
        "table.custom": ("console", ("idempotency_key", "workspace_id", "table_id", "expect_revision"), ()),
        "preset.list": ("read", ("workspace_id",), ("limit", "after")),
        "preset.get": ("read", ("workspace_id", "preset_id"), ()),
        "preset.save": ("console", ("idempotency_key", "workspace_id", "preset_id", "expect_revision", "spec"), ()),
        "preset.delete": ("console", ("idempotency_key", "workspace_id", "preset_id", "expect_revision"), ()),
        "run.list": ("read", (), ("workspace_id", "limit", "after")),
        "run.active": ("read", ("workspace_id",), ()),
        # Watch the workspace's discussions: ``runtime.discussion.changed`` per change (serve_workspace_subscriptions).
        "subscribe": ("read", ("workspace_id",), ()),
        "run.get": ("read", ("workspace_id", "run_id"), ("since_seq", "limit", "idempotency_key")),
        "run.member_models": ("console", ("workspace_id", "run_id", "member_id"), ()),
        "run.member_model": ("console", ("workspace_id", "run_id", "member_id", "expect_revision", "idempotency_key"),
                             ("model_id", "save_default", "reasoning_effort")),
        "run.start": ("console", ("workspace_id", "table_id", "expect_revision", "idempotency_key", "topic"), ()),
        "run.start_room": ("console", ("workspace_id", "spec", "idempotency_key", "topic"), ()),
        **{"run." + operation: ("console", ("workspace_id", "run_id", "expect_revision", "idempotency_key", *fields),
                                ("response",) if operation == "send" else ())
           for operation, fields in _COMMAND_FIELDS.items()},
    }.items()
})


def validate_params(method: str, value: Any) -> dict[str, Any]:
    required, optional = set(METHODS[method][1]), set(METHODS[method][2])
    if not isinstance(value, Mapping) or not required <= value.keys() or value.keys() - required - optional:
        missing = required - value.keys() if isinstance(value, Mapping) else set()
        raise DefinitionError("invalid_params", min(missing) if missing else "params")
    result = dict(value)
    _identities(result, method)
    _values(method, result)
    if method == "run.member_model":
        _member_selection(result)
    for key, read in _FIELD_READERS.items():
        if key in result:
            result[key] = read(result[key])
    parser = _SPEC_READERS.get(method)
    if parser is not None:
        result["spec"] = parser(result["spec"])
    return result


def _identities(result, method):
    for key in ("workspace_id", "target_workspace_id", "table_id", "preset_id", "run_id", "idempotency_key", "member_id", "task_id", "native_id", "client_scope", "request_id", "source_id"):
        if key in result:
            result[key] = identifier(result[key], key)
    if method != "run.list" and "after" in result and result["after"] is not None:
        result["after"] = identifier(result["after"], "after")
    for key in ("expect_revision", "expect_preset_revision", "generation", "since_seq"):
        if key in result:
            result[key] = revision(result[key], key, minimum=1 if key in {"expect_preset_revision", "generation"} else 0)


def _member_selection(result):
    revision(result["expect_revision"], minimum=1)
    if "reasoning_effort" in result:
        effort = result["reasoning_effort"]
        if ("model_id" in result or "save_default" in result or not isinstance(effort, str)
                or len(effort) > 64 or (effort and not effort.strip())):
            raise DefinitionError("invalid_model_selection", "reasoning_effort")
        result["reasoning_effort"] = effort.strip().lower()
    elif "model_id" in result:
        result.setdefault("save_default", False)
    else:
        raise DefinitionError("invalid_model_selection", "model_id")


def _values(method, result):
    if method == "run.respond":
        answer = result["result"]
        if not isinstance(answer, dict) or set(answer) != {"choice"} or not isinstance(answer["choice"], str):
            raise DefinitionError("unsupported_answer", "result")
    if "model_id" in result:
        result["model_id"] = text(result["model_id"], field="model_id", max_bytes=4096)
    if "save_default" in result and type(result["save_default"]) is not bool:
        raise DefinitionError("invalid_save_default", "save_default")
    if "limit" in result and (type(result["limit"]) is not int or not 1 <= result["limit"] <= (200 if method == "run.get" else 100)):
        raise DefinitionError("invalid_limit", "limit")
    if "confirm" in result and result["confirm"] is not True:
        raise DefinitionError("confirmation_required", "confirm")
    for key in ("topic", "message", "answer"):
        if key in result:
            if key == "topic" and method == "run.start_room" and result[key] == "":
                continue
            result[key] = text(result[key], field=key, max_bytes=8000 if key == "answer" else 12000)


def _response(value):
    try:
        return MessageResponse.parse(value).to_dict()
    except ValueError as exc:
        raise DefinitionError("invalid_response", "response") from exc


def _answer(value):
    if not isinstance(value, dict) or len(json.dumps(value)) > 65536:
        raise DefinitionError("invalid_answer", "result")
    return value


def _purpose(value):
    if value not in ("room", "table"):
        raise DefinitionError("invalid_purpose", "purpose")
    return value


_FIELD_READERS = {"purpose": _purpose, "participant": lambda v: ParticipantRef.parse(v).to_dict(),
                  "response": _response, "result": _answer}
_SPEC_READERS = {"run.start_room": RoomSpec.parse}


def command_body(operation: str, params: Mapping[str, Any]) -> dict[str, Any]:
    fields = (*_COMMAND_FIELDS[operation], *(k for k in METHODS["run." + operation][2] if k != "client_scope"))
    return {key: params[key] for key in fields if key in params}


def contract_descriptor() -> dict[str, Any]:
    return {
        "contract_version": CONTRACT_VERSION,
        "capacities": list(CAPACITIES), "auto_capacity": "auto", "styles": [s.value for s in TableStyle],
        "participant_fields": ["install_id", "instance_id"],
        "room_member_limit": ROOM_MEMBER_LIMIT,
        "run_phases": ["initializing", "open", "stopping", "paused", "ending", "ended", "failed"],
        "member_states": ["joining", "active", "removing", "removed"],
        "methods": {PREFIX + name: {"tier": tier, "required": list(required), "optional": list(optional)}
                    for name, (tier, required, optional) in sorted(METHODS.items())},
        "features": {"local_instances": True, "same_profile_instances": True, "presets": True,
                     "message_response_policy": True,
                     # A profile group is retired (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT):
                     # none starts or runs, and a saved group or Compare is no longer converted (no-legacy rule).
                     "profile_groups": False, "group_migration": False, "compare_import": False,
                     "group_models": False,
                     "instance_models": True,
                     "scheduled_conclusion": True,
                     "non_spatial_discussions": True,
                     "account_owned_rooms": True, "empty_instance_rooms": True,
                     "exact_stop": True, "human_input": True, "instance_presence": True,
                     "history": True, "remote_members": False, "realm_replication": False,
                     "agent_invitations": False, "automatic_failover": False},
    }
