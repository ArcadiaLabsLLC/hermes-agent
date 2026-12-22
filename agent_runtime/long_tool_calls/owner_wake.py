"""A finished background call or MCP job of a chat on the session owner, told to that chat.

The owner admits a notice only under an identity it can check for a repeat, and knows one for its own event types
alone: the fork's events, left on the completion queue, were refused five times and dropped, so the agent never
heard the result it was promised. Here such an event is handed to the owner as what it is to the chat, a background
process that finished: the agent carries on from it whether or not anybody watches, and a busy chat takes several
as one turn. A refusal that may pass (the gateway is stopping, its queue is full) is tried again.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import sys
from typing import Any

__layer__ = "stores"
__all__ = ["tell_the_owners_chat"]

logger = logging.getLogger(__name__)

_RETRY_AT_MOST_S = 60.0
#: Refusals that say the chat is gone or the notice is malformed, before it is given up (upstream's own count).
_PERMANENT_REFUSALS = 5


def tell_the_owners_chat(event: dict[str, Any], text: str, settle: Callable[[dict[str, Any]], Any]) -> bool:
    """Whether ``event`` is a chat's of the session owner this process runs, which then hears ``text``; ``settle`` is
    called with the event once it has, or can not any more."""

    gateway = sys.modules.get("gateway.run")
    runner = gateway._gateway_runner_ref() if gateway is not None else None
    loop = getattr(runner, "_gateway_loop", None)
    if not str(event.get("session_key") or "").startswith("agent:") or loop is None or loop.is_closed():
        return False
    asyncio.run_coroutine_threadsafe(_hand_over(runner, event, text, settle), loop)
    return True


async def _hand_over(runner: Any, event: dict[str, Any], text: str, settle: Callable[[dict[str, Any]], Any]) -> None:
    from gateway.run_profile_home import completion_event_scope_or_refuse

    what = str(event.get("tool") or event.get("job_id") or "call")
    # Its id is minted for this one call, so it needs no start time to tell two apart.
    notice = {**event, "type": "completion", "started_at": "", "_display_text": f"Background call finished: {what}"}
    permanent = step = 0
    while permanent < _PERMANENT_REFUSALS:
        try:
            scope = await completion_event_scope_or_refuse(runner, notice, "background call result")
            if scope is None:
                break
            async with scope:
                delivered = await runner._inject_watch_notification(text, notice)
        except Exception:
            logger.warning("a background call's result could not be handed to its chat", exc_info=True)
            delivered = False
        if delivered is not False:  # None: the chat it was for is gone
            break
        permanent += bool(notice.pop("_refusal_permanent", False))
        step += 1
        await asyncio.sleep(min(_RETRY_AT_MOST_S, 2.0 ** step))
    else:
        logger.warning("the result of background call %s was refused for good", event.get("session_id"))
    settle(event)
