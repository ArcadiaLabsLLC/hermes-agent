"""Lets your agents talk on chat platforms such as Telegram.

The door of the fork feature ``messaging``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``platforms/``: the p10 Telegram bridge: binds a platform chat to an agent, admits its senders, carries its messages
  and approval cards, and answers the ``runtime.messaging.*`` calls. The persona system, stores, bridge and approval
  cards are the fork's; the platform connection is upstream's own adapter used as a plain pipe behind
  ``upstream_adapter_transport`` (RT-MESSAGING-RETIRE-FORK-TELEGRAM retired the fork's own httpx Telegram transport
  after the opt-in trial). Off by default: the harness setting ``messaging_enabled`` is false, and both bundle
  manifests switch this part off (``packaging.switched_off_modules``). Plan
  ``docs/agent-runtime-harness/planned/p10-messaging-2026-10-19.md``. Its modules:

  - ``models`` (models): ``Platform``, ``Reason``, ``MessagingRefused``: the closed vocabularies;
  - ``bindings`` (stores): ``Binding`` / ``BindingStore``: a platform chat POINTS AT a persona instance, never a session;
  - ``operators`` (stores): ``Operator`` / ``OperatorStore``: who may talk; fail closed;
  - ``credentials`` (stores): ``bot_token`` / ``set_token`` / ``clear_token``: the bot token behind the host-store seam;
  - ``rpc`` (lanes): ``runtime.messaging.status|binding.*|operator.*|credential.*``;
  - ``status_feed`` (lanes): the lane baseline plus connection-scoped notifications of settled changes;
  - ``transport`` (models): ``Transport``: the protocol the bridge and approval cards talk to, and its values;
  - ``upstream_adapter_transport`` (lanes): ``TelegramUpstreamAdapterTransport``: upstream's adapter behind
    ``Transport``, the fork's sender gate at its intake;
  - ``bridge`` (lanes): ``MessagingBridge``: inbound, then a queued turn of the bound instance, then the settle's reply;
  - ``approvals`` (lanes): ``ApprovalCards``: an approval on a bound root as a platform card, answered via
    ``respond_operator_approval``;
  - ``serve_lane`` (lanes): ``start_messaging_bridge``: the bridge as a serve lane: setting + token + drain,
    reconciled per tick.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "ApprovalCards": "agent_runtime.messaging.platforms.approvals",
    "Binding": "agent_runtime.messaging.platforms.bindings",
    "BindingStore": "agent_runtime.messaging.platforms.bindings",
    "bridge": "agent_runtime.messaging.platforms.bridge",
    "Button": "agent_runtime.messaging.platforms.transport",
    "CALLBACK_PREFIX": "agent_runtime.messaging.platforms.approvals",
    "CallbackPress": "agent_runtime.messaging.platforms.transport",
    "card_choices": "agent_runtime.messaging.platforms.approvals",
    "credentials": "agent_runtime.messaging.platforms.credentials",
    "DiscordUpstreamAdapterTransport": "agent_runtime.messaging.platforms.upstream_adapter_transport",
    "FIELDS": "agent_runtime.messaging.platforms.bindings",
    "InboundMessage": "agent_runtime.messaging.platforms.transport",
    "LaneReason": "agent_runtime.messaging.platforms.serve_lane",
    "LaneState": "agent_runtime.messaging.platforms.serve_lane",
    "MessageRef": "agent_runtime.messaging.platforms.transport",
    "MessagingBridge": "agent_runtime.messaging.platforms.bridge",
    "MessagingLane": "agent_runtime.messaging.platforms.serve_lane",
    "MessagingRefused": "agent_runtime.messaging.platforms.models",
    "OnUpdate": "agent_runtime.messaging.platforms.transport",
    "Operator": "agent_runtime.messaging.platforms.operators",
    "OperatorStore": "agent_runtime.messaging.platforms.operators",
    "Platform": "agent_runtime.messaging.platforms.models",
    "QUEUED_NOTICE": "agent_runtime.messaging.platforms.bridge",
    "Reason": "agent_runtime.messaging.platforms.models",
    "RECENT_MAX": "agent_runtime.messaging.platforms.refused",
    "RefusedSenders": "agent_runtime.messaging.platforms.refused",
    "register": "agent_runtime.messaging.platforms.rpc",
    "rpc": "agent_runtime.messaging.platforms.rpc",
    "SendResult": "agent_runtime.messaging.platforms.transport",
    "serve_lane": "agent_runtime.messaging.platforms.serve_lane",
    "SignalUpstreamAdapterTransport": "agent_runtime.messaging.platforms.upstream_adapter_transport",
    "start_messaging_bridge": "agent_runtime.messaging.platforms.serve_lane",
    "StatusFeed": "agent_runtime.messaging.platforms.status_feed",
    "TelegramUpstreamAdapterTransport": "agent_runtime.messaging.platforms.upstream_adapter_transport",
    "Transport": "agent_runtime.messaging.platforms.transport",
    "Update": "agent_runtime.messaging.platforms.transport",
    "update_id_of": "agent_runtime.messaging.platforms.upstream_adapter_transport",
    "upstream_adapter_transport": "agent_runtime.messaging.platforms.upstream_adapter_transport",
    "UpstreamAdapterTransport": "agent_runtime.messaging.platforms.upstream_adapter_transport",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
