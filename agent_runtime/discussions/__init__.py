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

Importing it creates no files or workers: the serve binds the service. The surface is served lazily (PEP 562,
``lazy_door``): the modules import upstream's hosted-room code and other features' doors, so eager submodule imports
would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it (the single source of truth for __all__ and __getattr__); "<module>:<attr>" renames at
# the door. A name equal to its module's last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "DISCUSSION_CONTRACT_VERSION": "agent_runtime.discussions.contract:CONTRACT_VERSION",
    "DISCUSSION_METHODS": "agent_runtime.discussions.contract:METHODS",
    "DISCUSSION_PREFIX": "agent_runtime.discussions.contract:PREFIX",
    "DefinitionError": "agent_runtime.discussions.definitions",
    "DiscussionError": "agent_runtime.discussions.run_values",
    "DiscussionWatch": "agent_runtime.discussions.rpc",
    "bind_discussions": "agent_runtime.discussions.service:bind",
    "console_actor_id": "agent_runtime.discussions.rpc",
    "discussion_service": "agent_runtime.discussions.service:get_service",
    "discussion_subscription": "agent_runtime.discussions.rpc:subscription",
    "execute_discussion": "agent_runtime.discussions.rpc:execute",
    "requesting_launcher": "agent_runtime.discussions.app_functions",
    "running_room_seats": "agent_runtime.discussions.service",
    "shutdown_discussions": "agent_runtime.discussions.service:shutdown",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
