"""What one agent asks another while chats run on the session owner, and the answer that comes back.

The door of the fork feature ``agent-requests``: running-work, the serve, the harness CLI and the RPC methods import
only the names in ``__all__``; the modules here import one another, never this door.

- ``agent_chat/``: the agent-chat tool's handlers.
- ``agent_chat_dispatch/``: every ``agent_chat_send``: the request queued on the target's chat root, its reply to
  the sender, or the one peer call to a paired machine.
- ``agent_request_route``: where an agent request goes, one route from the target an agent names.
- ``chat_turn_target``: which persona and instance a send reaches, and whether its relay chain, its target and a
  retired placement let it: asked before any send is accepted.
- ``delivery_turn``: the reply turn a settled request queues on its sender's root, and the block it carries.
- ``dispatch_session_policy``: which chat session a dispatched agent-to-agent task lands in, one authority.
- ``owner_route``: the slot the process entry fills with this door, for the tools that send, list and stop requests.
- ``target_policy``: the target-ambiguity policy for agent-chat and mission-chat targeting.
- ``on_owner``: sends the request, keeps its note, delivers its answer or stops it.
- ``ending``: how the request's turn ended, in the words the asking agent reads.
- ``from_peer``: a paired install's request, run here.

Its module outside the home:

- ``tools/agent_chat_tool.py``: registers the agent chat tools an agent uses to send another agent a task and
  read its threads, the handlers living in ``agent_chat/``.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS: dict[str, str] = {
    "accept_peer_request": "agent_runtime.agent_requests.from_peer",
    "addressing": "agent_runtime.agent_requests.agent_chat.addressing",
    "agent_add_instance": "agent_runtime.agent_requests.agent_chat.instances",
    "agent_chat_dispatch": "agent_runtime.agent_requests.agent_chat_dispatch",
    "AGENT_CHAT_SEND_SCHEMA": "agent_runtime.agent_requests.agent_chat.schemas",
    "agent_chat_threads": "agent_runtime.agent_requests.agent_chat.threads",
    "cancel_turn_requests": "agent_runtime.agent_requests.agent_chat_dispatch.local",
    "chat_turn_target": "agent_runtime.agent_requests.chat_turn_target",
    "coerce_optional_flag": "agent_runtime.agent_requests.dispatch_session_policy",
    "delivery_turn": "agent_runtime.agent_requests.delivery_turn",
    "derive_dispatch_title": "agent_runtime.agent_requests.dispatch_session_policy",
    "dispatch_turn_request_id": "agent_runtime.agent_requests.agent_chat_dispatch.local",
    "evaluate_target": "agent_runtime.agent_requests.target_policy",
    "far_result": "agent_runtime.agent_requests.agent_chat_dispatch.remote",
    "format_dispatch_delivery": "agent_runtime.agent_requests.delivery_turn",
    "HARNESS_QUERY_SCHEMA": "agent_runtime.agent_requests.agent_chat.query",
    "in_flight_requests": "agent_runtime.agent_requests.agent_chat_dispatch.local",
    "install_owner_route": "agent_runtime.agent_requests.owner_route",
    "KILL_GRACE_SECONDS": "agent_runtime.agent_requests.agent_chat_dispatch.outcome",
    "local": "agent_runtime.agent_requests.agent_chat_dispatch.local",
    "PEER_DIAL_TIMEOUT_SECONDS": "agent_runtime.agent_requests.agent_chat_dispatch.remote",
    "REASON_CLARIFY_TOKEN": "agent_runtime.agent_requests.dispatch_session_policy",
    "REASON_EXPLICIT_NEW_SESSION": "agent_runtime.agent_requests.dispatch_session_policy",
    "REASON_EXPLICIT_SESSION_ID": "agent_runtime.agent_requests.dispatch_session_policy",
    "REASON_POLICY_NEW_PER_DISPATCH": "agent_runtime.agent_requests.dispatch_session_policy",
    "REASON_POLICY_STICKY": "agent_runtime.agent_requests.dispatch_session_policy",
    "REASON_STICKY_DEFAULT": "agent_runtime.agent_requests.dispatch_session_policy",
    "REMOTE_UNREACHABLE_REASON": "agent_runtime.agent_requests.agent_chat_dispatch.remote",
    "request_of": "agent_runtime.agent_requests.agent_chat_dispatch.local",
    "REQUEST_ORIGIN_KEY": "agent_runtime.agent_requests.agent_chat_dispatch.local",
    "request_remote_cancel": "agent_runtime.agent_requests.agent_chat_dispatch.remote",
    "resolve_chat_lane_target": "agent_runtime.agent_requests.agent_chat.threads",
    "resolve_dispatch_session_decision": "agent_runtime.agent_requests.dispatch_session_policy",
    "resolve_send_target": "agent_runtime.agent_requests.agent_chat.addressing",
    "retired_persona_instance_payload": "agent_runtime.agent_requests.chat_turn_target",
    # Read off this door as an object: it is the route ``owner_route.install_owner_route`` is handed.
    "chain_of_the_turn": "agent_runtime.agent_requests.on_owner",
    "note_far_request": "agent_runtime.agent_requests.on_owner",
    "owner_requests": "agent_runtime.agent_requests.on_owner",
    "send_request": "agent_runtime.agent_requests.on_owner",
    "sender_persona": "agent_runtime.agent_requests.delivery_turn",
    "SendRefused": "agent_runtime.agent_requests.owner_route",
    "settle_requests": "agent_runtime.agent_requests.on_owner",
    "stop_peer_request": "agent_runtime.agent_requests.from_peer",
    "stop_request": "agent_runtime.agent_requests.on_owner",
    "target_policy": "agent_runtime.agent_requests.target_policy",
    "TargetCandidate": "agent_runtime.agent_requests.target_policy",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
