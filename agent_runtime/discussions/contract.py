"""The additive Discussion RPC contract. Importing it never initializes a store."""
from __future__ import annotations

from typing import Any, Mapping
from .definitions import CAPACITIES, TableStyle, DefinitionError, ParticipantRef, identifier, revision
from .run_store import text
from .room_definition import RoomSpec, ROOM_MEMBER_LIMIT
from .group_migration_values import member_targets
from .compare_archive import compare_source
import json
from gateway.hosted_room_message_intent import MessageResponse

__layer__ = "stores"

CONTRACT_VERSION = 1
PREFIX = "runtime.discussion."
# Each method owns an exact parameter shape; body keys are not accepted by a
# catch-all action endpoint. Explicit fields also drive the compatibility fixture.
METHODS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "capabilities": ("read", (), ()),
    "workspaces": ("read", (), ()),
    "roster": ("read", ("workspace_id",), ()),
    "table.list": ("read", ("workspace_id",), ("limit", "after")),
    "table.get": ("read", ("workspace_id", "table_id"), ()),
    "table.save": ("console", ("workspace_id", "table_id", "expect_revision", "spec"), ()),
    "table.delete": ("console", ("workspace_id", "table_id", "expect_revision"), ()),
    "table.load_preset": ("console", ("workspace_id", "table_id", "preset_id", "expect_revision", "expect_preset_revision"), ()),
    "table.revert": ("console", ("workspace_id", "table_id", "expect_revision"), ()),
    "table.custom": ("console", ("workspace_id", "table_id", "expect_revision"), ()),
    "preset.list": ("read", ("workspace_id",), ("limit", "after")),
    "preset.get": ("read", ("workspace_id", "preset_id"), ()),
    "preset.save": ("console", ("workspace_id", "preset_id", "expect_revision", "spec"), ()),
    "preset.delete": ("console", ("workspace_id", "preset_id", "expect_revision"), ()),
    "run.list": ("read", ("workspace_id",), ("limit", "after")),
    "run.active": ("read", ("workspace_id",), ()),
    # Watch the workspace's discussions: ``runtime.discussion.changed`` per change (serve_workspace_subscriptions).
    "subscribe": ("read", ("workspace_id",), ()),
    "run.get": ("read", ("workspace_id", "run_id"), ("since_seq", "limit")),
    "run.member_models": ("console", ("workspace_id", "run_id", "member_id"), ()),
    "run.member_model": ("console", ("workspace_id", "run_id", "member_id", "model_id"), ("save_default",)),
    "run.start": ("console", ("workspace_id", "table_id", "expect_revision", "idempotency_key", "topic"), ()),
    "run.start_room": ("console", ("workspace_id", "spec", "idempotency_key", "topic"), ()),
    "run.prepare_compare": ("console", ("workspace_id", "client_scope", "source"), ()),
    "run.resolve_compare": ("console", ("workspace_id", "client_scope", "source_id"), ()),
    "run.append_compare": ("console", ("workspace_id", "client_scope", "run_id", "index", "data"), ()),
    "run.finish_compare": ("console", ("workspace_id", "client_scope", "run_id"), ()),
    "run.migrate_group": ("console", ("workspace_id", "run_id", "client_scope", "expect_revision", "target_workspace_id", "members"), ()),
    "run.respond": ("console", ("workspace_id", "run_id", "expect_revision", "idempotency_key",
                                 "task_id", "generation", "native_id", "request_id", "result"), ()),
}
_COMMAND_FIELDS = {
    "send": ("message",), "stop": (), "end": (), "invite": ("participant",),
    "remove": ("member_id",), "answer": ("task_id", "generation", "native_id", "answer"),
    "retry": ("task_id", "generation", "confirm"),
    "abandon": ("task_id", "generation", "native_id", "confirm"),
}
for _operation, _fields in _COMMAND_FIELDS.items():
    METHODS["run." + _operation] = ("console", ("workspace_id", "run_id", "expect_revision", "idempotency_key", *_fields),
                                   ("response",) if _operation == "send" else ())

for _method, (_tier, _required, _optional) in tuple(METHODS.items()):
    if "client_scope" not in _required:
        METHODS[_method] = (_tier, _required, (*_optional, "client_scope"))


def validate_params(method: str, value: Any) -> dict[str, Any]:
    required, optional = set(METHODS[method][1]), set(METHODS[method][2])
    if not isinstance(value, Mapping) or not required <= value.keys() or value.keys() - required - optional:
        raise DefinitionError("invalid_params", "params")
    result = dict(value)
    _identities(result)
    _values(method, result)
    for key, read in _FIELD_READERS.items():
        if key in result:
            result[key] = read(result[key])
    parser = _SPEC_READERS.get(method)
    if parser is not None:
        result["spec"] = parser(result["spec"])
    return result


def _identities(result):
    for key in ("workspace_id", "target_workspace_id", "table_id", "preset_id", "run_id", "idempotency_key", "member_id", "task_id", "native_id", "client_scope", "request_id", "source_id"):
        if key in result:
            result[key] = identifier(result[key], key)
    if "after" in result and result["after"] is not None:
        result["after"] = identifier(result["after"], "after")
    for key in ("expect_revision", "expect_preset_revision", "generation", "since_seq"):
        if key in result:
            result[key] = revision(result[key], key, minimum=1 if key in {"expect_preset_revision", "generation"} else 0)


def _values(method, result):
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


_FIELD_READERS = {"participant": lambda v: ParticipantRef.parse(v).to_dict(),
                  "response": _response, "result": _answer, "members": member_targets, "source": compare_source}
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
                     # none starts or runs; a saved one is adopted into an agent room (``group_migration``).
                     "profile_groups": False, "group_migration": True, "compare_import": True,
                     "group_models": False,
                     "instance_models": True,
                     "scheduled_conclusion": True,
                     "non_spatial_discussions": True,
                     "account_owned_rooms": True, "empty_instance_rooms": True,
                     "exact_stop": True, "human_input": True, "instance_presence": True,
                     "history": True, "remote_members": False, "realm_replication": False,
                     "agent_invitations": False, "automatic_failover": False},
    }
