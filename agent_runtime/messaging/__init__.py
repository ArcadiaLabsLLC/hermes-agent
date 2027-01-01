"""Lets your agents talk on chat platforms such as Telegram, and keeps the fork's side of upstream's messaging gateway.

The door of the fork feature ``messaging``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders and module:

- ``platforms/``: an agent's own bot on a chat app, connected by upstream's gateway in the chat owner: its record, the
  guard without which none is connected, the gate at each app's intake, and the ``runtime.messaging.*`` verbs. Manual
  ``docs/agent-runtime-harness/03-transport-and-wire.md`` § Messaging methods.
- ``upstream_gateway/``: the fork's side of upstream's messaging gateway: what an external gateway's channel credential
  may reach and when (``gateway_channel``), which home a gateway booted under (``gateway_home_receipt``), and the
  ``hermes gateway`` command's fork half: the persisted interpreter, the uid guard, the boot receipt and a child's
  profile argument (``gateway_boot``).
- ``locations``: where messaging keeps its machine-local JSON state: the agents' bots and the
  messages an external gateway sent.
- ``message_times``: the time in front of a message is read back whatever its time zone is called.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "bots_here": "agent_runtime.messaging.platforms.guard",
    "build_gateway_home_receipt": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "channel_session_key": "agent_runtime.messaging.upstream_gateway.gateway_channel",
    "channel_target_refusal": "agent_runtime.messaging.upstream_gateway.gateway_channel",
    "channel_turn": "agent_runtime.messaging.upstream_gateway.channel_turns",
    "ChannelTurnRefused": "agent_runtime.messaging.upstream_gateway.channel_turns",
    "emit_gateway_home_receipt": "agent_runtime.messaging.upstream_gateway.gateway_boot",
    "env_key_names": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "explicit_profile_arg": "agent_runtime.messaging.upstream_gateway.gateway_boot",
    "external_access_on": "agent_runtime.messaging.upstream_gateway.gateway_channel",
    "gateway_channel": "agent_runtime.messaging.upstream_gateway.gateway_channel",
    "gateway_home_receipt": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "is_channel_caller": "agent_runtime.messaging.upstream_gateway.gateway_channel",
    "ManagedPythonUnavailable": "agent_runtime.messaging.upstream_gateway.gateway_boot",
    "messaging_bots_dir": "agent_runtime.messaging.locations",
    "messaging_dir": "agent_runtime.messaging.locations",
    "MESSAGING_VERBS": "agent_runtime.messaging.platforms.verbs",
    "MessagingRefused": "agent_runtime.messaging.platforms.models",
    "Platform": "agent_runtime.messaging.platforms.models",
    "note_whether_one_is_on": "agent_runtime.messaging.platforms.bots",
    "posix_uid_or_zero": "agent_runtime.messaging.upstream_gateway.gateway_boot",
    "profile_name_of": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "put_the_guard_on": "agent_runtime.messaging.platforms.guard",
    "read_every_zone_name": "agent_runtime.messaging.message_times",
    "Reason": "agent_runtime.messaging.platforms.models",
    "REASON_EXTERNAL_ACCESS_OFF": "agent_runtime.messaging.upstream_gateway.gateway_channel",
    "RESOLUTION_ACTIVE_PROFILE_MARKER": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "RESOLUTION_DEFAULT": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "RESOLUTION_ENV_PROFILE_DIR": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "RESOLUTION_FLAG": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "RESOLUTION_RUNGS": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "resolve_managed_python": "agent_runtime.messaging.upstream_gateway.gateway_boot",
    "run_messaging_verb": "agent_runtime.messaging.platforms.verbs",
    "guests_words_found": "agent_runtime.messaging.platforms.chats",
    "with_a_guest": "agent_runtime.messaging.platforms.chats",
    "suspicious_home_row": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
    "wrapper_profiles": "agent_runtime.messaging.upstream_gateway.gateway_home_receipt",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
