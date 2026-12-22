"""Several agents talk through a topic, with Hermes publishing participant state and progress.

The door of the fork feature ``discussions``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``contract``: The additive Discussion RPC contract: its methods, tiers and parameter checks.
- ``rpc``: What a ``runtime.discussion.*`` call does: routes one operation and says what a ``subscribe`` watches.
- ``definition_rpc``: Handles account-bound reads, edits and commit notices for discussion tables and presets.
- ``run_rpc``: Handles discussion run calls: lists active runs, starts a table or room run and projects a run.
- ``definitions``: The immutable table and preset values: participants, settings, seats and their shape checks.
- ``definition_store``: Stores table and preset definitions per install, with revision-checked saves.
- ``run_store``: Stores durable room admissions and command intents, claiming tables and instances in one transaction.
- ``run_schema``: Creates and versions the discussion run database schema under one write transaction.
- ``run_records``: Reads and advances run and member records, checking revisions and claiming table members.
- ``run_admission``: Admits one spatial or non-spatial discussion run atomically.
- ``run_values``: The shared run identity values (run, member and session ids) and the safe refusal error.
- ``attempt_store``: Stores each member turn's native-turn join and any pending human input.
- ``service``: One owned runtime over the hosted-room worker; the serve binds it and hands it the change feed.
- ``native``: Runs and recovers a member's instance-bound turn on the native Mission Control execution lane.
- ``native_context``: Resolves the host-selected runtime and the Mission Control participants, read as the account
  that owns the discussion.
- ``authority_members``: A member's turn, question, approval and model as those of a hidden chat of its own profile on
  the session authority, acting for whoever sent the room message; the service takes it instead of ``native`` when it
  is given an ``AuthorityClient``. A room from before goes on: its members' old chats move when first used.
- ``executions``: The execution adapter: runs native member turns on the room scheduler and settles a turn whose
  serve died at the room's next command.
- ``session_rpc``: Carries one room task to a member's native session over either execution adapter.
- ``room_state``: Room policy and read projection over the hosted-room journal: roster, limits, publish, retention
  and the room view.
- ``room_commands``: Applies room commands idempotently: send, invite, remove, stop, cancel, respond, answer, retry,
  abandon.
- ``room_definition``: The non-spatial room configuration and the execution-only projection a run uses.
- ``room_display``: Resolves the words and state codes every discussion surface shows for a room and its tasks.
- ``room_owner``: Scopes a room to the account that owns it and refuses other accounts.
- ``member_models``: Reads and switches a room member's model, with its context fill, through the execution
  adapter's one model write.
- ``member_schema``: The discussion member table's columns and the record a member row reads as.
- ``app_functions``: Connection-bound app functions for admitted runs.
- ``hosted_room_driver_ext``: Independent-member observation for upstream's hosted-room runtime.
- ``hosted_room_message_intent``: Reads each message's response policy: who should answer and how, and the
  published watermark.
- ``hosted_room_limits``: The host-declared discussion limits and the scheduled conclusion turn.
- ``hosted_room_parallel_admission``: Picks which members may answer the same public message in parallel.
- ``hosted_room_history_pins``: Pins and unpins a meeting transcript the host chose to keep.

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
    "DefinitionAccess": "agent_runtime.discussions.definition_store",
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
    "conclude_discussion": "agent_runtime.discussions.hosted_room_limits",
    "console_actor_id": "agent_runtime.discussions.rpc",
    "discussion_digest": "agent_runtime.discussions.run_values:digest",
    "discussion_run_id": "agent_runtime.discussions.run_values",
    "discussion_subscription": "agent_runtime.discussions.rpc:subscription",
    "effective_capacity": "agent_runtime.discussions.definitions",
    "execute_discussion": "agent_runtime.discussions.rpc:execute",
    "hosted_room_history_pins": "agent_runtime.discussions.hosted_room_history_pins",
    "independent_members": "agent_runtime.discussions.hosted_room_parallel_admission",
    "native_context": "agent_runtime.discussions.native_context",
    "plan_seats": "agent_runtime.discussions.definitions",
    "published_watermark": "agent_runtime.discussions.hosted_room_message_intent",
    "requesting_launcher": "agent_runtime.discussions.app_functions",
    "response_from_payload": "agent_runtime.discussions.hosted_room_message_intent",
    "response_guidance": "agent_runtime.discussions.hosted_room_message_intent",
    "room_state": "agent_runtime.discussions.room_state",
    "rpc": "agent_runtime.discussions.rpc",
    "service": "agent_runtime.discussions.service",
    "task_round_index": "agent_runtime.discussions.hosted_room_limits",
    "validate_discussion_params": "agent_runtime.discussions.contract:validate_params",
    "with_independent_members": "agent_runtime.discussions.hosted_room_driver_ext",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
