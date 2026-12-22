"""Execution for every ``agent_chat_send`` — the target's turn runs natively in this Hermes.

Every agent request is sent at once (owner 2026-12-04: "it should just send it
right away no wait needed, remove the wait feature for now"): the sender's tool call
returns a handle immediately, and the answer comes back as a
message in the sender's thread later, when the sender is idle.

A request is one lent turn of the target's chat on that chat's session owner; ``agent_runtime.agent_requests`` sends it,
notes it, and answers its sender when it ends.

THE PACKAGE MAP (rule 16)
-------------------------
Policy:

- ``outcome``: the reply's refusal rewrites and the peer frame payload reader.

Lanes:

- ``remote``: the cross-install leg: one call to a paired install and what came back.
- ``local``: the request: its ids, what is in flight, its cancel, and the summary for the caller.
"""

from __future__ import annotations

__all__ = [
    "KILL_GRACE_SECONDS",
    "PEER_DIAL_TIMEOUT_SECONDS",
    "build_peer_execute_params",
    "cancel_turn_requests",
    "dispatch_id_of_turn_request",
    "dispatch_turn_request_id",
    "in_flight_requests",
    "parse_reply_payload",
    "request_cancel",
    "request_of",
    "summarize_for_caller",
]

from agent_runtime.running_work.dispatch.agent_chat_dispatch.outcome import (  # __all__ + the test-pinned privates
    KILL_GRACE_SECONDS,
    SERVE_STDOUT_EVENT,
    _detached_error_text,
    parse_reply_payload,
)
from agent_runtime.running_work.dispatch.agent_chat_dispatch.remote import (
    PEER_DIAL_TIMEOUT_SECONDS,
    _remote_reply_payload,
    build_peer_execute_params,
)
from agent_runtime.running_work.dispatch.agent_chat_dispatch.local import (
    cancel_turn_requests,
    dispatch_id_of_turn_request,
    dispatch_turn_request_id,
    in_flight_requests,
    request_cancel,
    request_of,
    summarize_for_caller,
)

__layer__ = "lanes"
