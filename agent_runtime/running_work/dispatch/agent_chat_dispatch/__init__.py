"""Execution for every ``agent_chat_send`` — the target's turn runs natively in this Hermes.

Every agent request is sent at once (owner 2026-12-04: "it should just send it
right away no wait needed, remove the wait feature for now"): the sender's tool call
returns a handle immediately, and :mod:`agent_runtime.running_work.dispatch.delivery_turn`
forges the answer back into the sender's thread later, when the sender is idle.

ONE HERMES, ONE PATH (owner ruling 2026-11-21, row
``RT-AGENT-DISPATCH-RUNS-AS-A-NATIVE-TURN-IN-THE-SAME-HERMES``): the turn enters the
mission-chat door in the serve, sharing its approvals, model reads and background-job
registry with every other turn. A nested send from a dispatched turn is admitted like
any serve-hosted turn's.

WHERE THE TURN RUNS
-------------------
A request is an ordinary queued send on the target's chat root (row
``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``): the queued-send runner holds it,
runs it and survives a restart; when it settles, ``local.reply_to_sender`` queues one reply on the
sender's root. There is no request record.

THE PACKAGE MAP (rule 16)
-------------------------
Policy:

- ``outcome``: the reply's refusal rewrites and the peer frame payload reader.

Lanes:

- ``remote``: the cross-install leg: one call to a paired install, its answer sent back as the reply.
- ``local``: the request: its ids, its target root, the queued send, the reply, its cancel, and the
  summary for the caller.

Entry points: ``agent_chat_send`` (``tools/agent_chat_tool``) -> ``local.queue_request`` -> the send
queue -> the serve's settle hook -> ``local.reply_to_sender``; a cross-install request ->
``remote.start_far_request`` -> ``outcome.parse_reply_payload``; ``agent_chat_dispatches`` ->
``local.summarize_for_caller``. W0-G6 does not walk
``tools/`` (a fork-only tree in an upstream directory), so the layers below are
declared for the day it does.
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
    "queue_request",
    "reply_to_sender",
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
    request_remote_cancel,
)
from agent_runtime.running_work.dispatch.agent_chat_dispatch.local import (
    cancel_turn_requests,
    dispatch_id_of_turn_request,
    dispatch_turn_request_id,
    in_flight_requests,
    queue_request,
    reply_to_sender,
    request_cancel,
    request_of,
    summarize_for_caller,
)

__layer__ = "lanes"
