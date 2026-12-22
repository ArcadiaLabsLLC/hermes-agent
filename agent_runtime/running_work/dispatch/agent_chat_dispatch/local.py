"""A request to another agent here: its ids, what is in flight, its stop and its summary for the caller.

A request is one lent turn on its target's chat, run by the chat's session owner and answered back to its sender by
the serve's pass (``agent_runtime.agent_requests``, reached through ``dispatch.owner_route``).

Map: ``agent_runtime/running_work/dispatch/agent_chat_dispatch/__init__.py``.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from agent_runtime.chat_turn import ORIGIN_ARG, STATE_RUNNING

__layer__ = "lanes"

#: The origin key a request's turn carries: who asked whom, for what, from which turn.
REQUEST_ORIGIN_KEY = "agent_request"
#: The ``turn_request_id`` a request's turn runs under (here and on a paired install's ``peer.agent_chat.*``).
DISPATCH_TURN_REQUEST_PREFIX = "agent-dispatch-"


def mint_dispatch_id() -> str:
    """A request handle. Short, opaque, and stable across processes."""

    return f"dispatch-{uuid.uuid4().hex[:12]}"


def dispatch_turn_request_id(dispatch_id: str) -> str:
    """The turn request id a request's turn runs under."""

    return f"{DISPATCH_TURN_REQUEST_PREFIX}{dispatch_id}"


def dispatch_id_of_turn_request(turn_request_id: Any) -> str:
    """:func:`dispatch_turn_request_id`'s inverse; ``""`` for any other turn."""

    text = str(turn_request_id or "").strip()
    return text[len(DISPATCH_TURN_REQUEST_PREFIX):] if text.startswith(DISPATCH_TURN_REQUEST_PREFIX) else ""


def request_of(entry: Any) -> dict[str, Any] | None:
    """The request a run carries, or None for any other run."""

    request = (entry.args.get(ORIGIN_ARG) or {}).get(REQUEST_ORIGIN_KEY)
    return request if isinstance(request, dict) and request.get("dispatch_id") else None


def in_flight_requests() -> list[Any]:
    """Every request whose answer is still owed, oldest first."""

    from agent_runtime.running_work.dispatch.owner_route import owner_route

    return owner_route().owner_requests()


def find_request(dispatch_id: str) -> Any | None:
    return next((entry for entry in in_flight_requests()
                 if request_of(entry)["dispatch_id"] == str(dispatch_id or "")), None)


def request_cancel(dispatch_id: str, *, reason: str = "operator_cancel") -> dict[str, Any]:
    """Cancel one request: ``stopping`` (its turn runs, or a paired install is asked to stop it), ``cancelled`` (it had
    not started) or ``already_finished``. Its answer still comes and says it was stopped."""

    from agent_runtime.running_work.dispatch.owner_route import owner_route

    dispatch_id = str(dispatch_id or "")
    outcome = owner_route().stop_request(dispatch_id, reason=reason)
    if outcome is None:
        return {"dispatch_id": dispatch_id, "outcome": "already_finished"}
    return {"dispatch_id": dispatch_id, "outcome": outcome, "reason": reason}


def cancel_turn_requests(sender_root: str, parent_turn_id: str, *, reason: str) -> list[dict[str, Any]]:
    """Stop every request the stopped turn ``parent_turn_id`` on ``sender_root`` sent; their answers."""

    owned = [request_of(entry)["dispatch_id"] for entry in in_flight_requests()
             if request_of(entry).get("sender_root") == sender_root
             and request_of(entry).get("parent_turn_id") == parent_turn_id]
    return [request_cancel(dispatch_id, reason=reason) for dispatch_id in owned]


def summarize_for_caller(entry: Any) -> dict[str, Any]:
    """The bounded shape ``agent_chat_dispatches`` returns for one request still waiting or running."""

    request = request_of(entry) or {}
    dispatched_at = float(request.get("dispatched_at") or 0.0)
    return {
        "dispatch_id": request.get("dispatch_id"),
        "target_persona": request.get("target_persona"),
        "target_instance_id": request.get("target_instance_id") or None,
        "title": request.get("title") or None,
        "ask_excerpt": str(request.get("ask") or "")[:200],
        "state": "running" if entry.state == STATE_RUNNING else "queued",
        "notify_operator": bool(request.get("notify_operator")),
        "dispatched_at": dispatched_at or None,
        "parent_turn_id": request.get("parent_turn_id") or None,
        "elapsed_seconds": int(max(0.0, time.time() - dispatched_at)) if dispatched_at else None,
        "session_id": entry.root_session_id,
    }
