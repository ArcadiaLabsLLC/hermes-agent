"""Several agents talk through a topic, with Hermes publishing participant state, progress and available recovery actions.

The door of the fork feature ``discussions``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``contract``: the additive Discussion RPC contract (methods, tiers, parameter checks).
- ``rpc``: what a ``runtime.discussion.*`` call does: routes one operation, says what a ``subscribe`` watches.
- ``definition_rpc`` / ``run_rpc``: definition authoring handlers; run projections and admissions.
- ``definitions`` / ``definition_store``: immutable table and preset values; their revision-checked store.
- ``run_store`` / ``run_schema`` / ``run_records`` / ``run_admission`` / ``run_values``: durable room admission and
  command intents, their schema, atomic records, one admission, and the shared run identity and refusal values.
- ``attempt_store``: native-turn joins and pending human input.
- ``service``: one owned runtime over the hosted-room worker; the serve binds it and hands it the change feed.
- ``native`` / ``native_context`` / ``executions`` / ``session_rpc``: instance-bound turns, participant resolution,
  the execution adapter and the exact room-task transport.
- ``room_state`` / ``room_commands`` / ``room_definition`` / ``room_display`` / ``room_owner``: room policy and read
  projection, idempotent commands, configuration, the words every surface reads, and the account scope.
- ``member_models`` / ``member_schema``: room model controls and optional persona ownership.
- ``app_functions``: connection-bound app functions for admitted runs.
- ``hosted_room_driver_ext``: independent-member observation for upstream's hosted-room runtime.
- ``hosted_room_message_intent`` / ``hosted_room_limits`` / ``hosted_room_parallel_admission`` /
  ``hosted_room_history_pins``: per-message response policy, the host-declared limits and conclusion, which members
  may answer in parallel, and explicitly retained meeting transcripts.

Importing it creates no files or workers: the serve binds the service. The surface is served lazily (PEP 562,
``lazy_door``): the modules import upstream's hosted-room code and other features' doors, so eager submodule imports
would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it (the single source of truth for __all__ and __getattr__); "<module>:<attr>" renames at
# the door. A name equal to its module's last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "AttemptStore": "agent_runtime.discussions.attempt_store",
    "DEFAULT_LIMITS": "agent_runtime.discussions.hosted_room_limits",
    "DISBAND_DEFERRED": "agent_runtime.discussions.room_state",
    "DISCUSSION_CONTRACT_VERSION": "agent_runtime.discussions.contract:CONTRACT_VERSION",
    "DISCUSSION_METHODS": "agent_runtime.discussions.contract:METHODS",
    "DISCUSSION_PREFIX": "agent_runtime.discussions.contract:PREFIX",
    "DefinitionError": "agent_runtime.discussions.definitions",
    "DefinitionKind": "agent_runtime.discussions.definition_store",
    "DefinitionStore": "agent_runtime.discussions.definition_store",
    "DiscussionError": "agent_runtime.discussions.run_values",
    "DiscussionLimits": "agent_runtime.discussions.hosted_room_limits",
    "DiscussionService": "agent_runtime.discussions.service",
    "DiscussionWatch": "agent_runtime.discussions.rpc",
    "InstanceExecution": "agent_runtime.discussions.executions",
    "MAX_REVISION": "agent_runtime.discussions.definitions",
    "NativeContext": "agent_runtime.discussions.native_context",
    "ParticipantRef": "agent_runtime.discussions.definitions",
    "PresetSpec": "agent_runtime.discussions.definitions",
    "ResponseMode": "agent_runtime.discussions.hosted_room_message_intent",
    "RoomSpec": "agent_runtime.discussions.room_definition",
    "RunStore": "agent_runtime.discussions.run_store",
    "TableSpec": "agent_runtime.discussions.definitions",
    "apply_preset": "agent_runtime.discussions.definitions",
    "attempt_store": "agent_runtime.discussions.attempt_store",
    "bind_discussions": "agent_runtime.discussions.service:bind",
    "conclude_discussion": "agent_runtime.discussions.hosted_room_limits:_conclude",
    "console_actor_id": "agent_runtime.discussions.rpc",
    "discussion_digest": "agent_runtime.discussions.run_values:digest",
    "discussion_run_id": "agent_runtime.discussions.run_values",
    "discussion_service": "agent_runtime.discussions.service:get_service",
    "discussion_subscription": "agent_runtime.discussions.rpc:subscription",
    "effective_capacity": "agent_runtime.discussions.definitions",
    "execute_discussion": "agent_runtime.discussions.rpc:execute",
    "hosted_room_history_pins": "agent_runtime.discussions.hosted_room_history_pins",
    "independent_members": "agent_runtime.discussions.hosted_room_parallel_admission",
    "initialize_runs": "agent_runtime.discussions.run_schema",
    "native_context": "agent_runtime.discussions.native_context",
    "plan_seats": "agent_runtime.discussions.definitions",
    "published_watermark": "agent_runtime.discussions.hosted_room_message_intent",
    "requesting_launcher": "agent_runtime.discussions.app_functions",
    "response_from_payload": "agent_runtime.discussions.hosted_room_message_intent",
    "response_guidance": "agent_runtime.discussions.hosted_room_message_intent",
    "room_state": "agent_runtime.discussions.room_state",
    "rpc": "agent_runtime.discussions.rpc",
    "run_schema_ready": "agent_runtime.discussions.run_schema",
    "running_room_seats": "agent_runtime.discussions.service",
    "service": "agent_runtime.discussions.service",
    "shutdown_discussions": "agent_runtime.discussions.service:shutdown",
    "task_round_index": "agent_runtime.discussions.hosted_room_limits",
    "validate_discussion_params": "agent_runtime.discussions.contract:validate_params",
    "with_independent_members": "agent_runtime.discussions.hosted_room_driver_ext",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
