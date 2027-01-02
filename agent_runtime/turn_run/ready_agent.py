"""A new chat's agent, built before its first message, so that message finds it as a second one does.

It is the chat's own turn, stopped where its agent is ready: the gateway's steps and the agent's policy
(``authority_policy.authority_turn``) run as they are, and nothing of them is repeated here. The gateway keeps the
agent as it keeps any (its limit, its idle time), and the turn reuses it only under the gateway's own key and the
policy's own look at the tools it withholds, and one nobody wrote to yet only while every setting it was built from
stands (:func:`settings_changed`): one built before the model, the tools or the permission changed is built again. The turn waits on the chat's lock (``operator_turn_scopes.scopes``), so there is never a second one beside it.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime
from typing import Any

from agent_runtime.chat_binding import part_of_loading
from agent_runtime.vocabulary import RpcCaller

__layer__ = "lanes"
__all__ = ["begin_ready_agent", "built_from", "make_agent_ready", "settings_changed"]

logger = logging.getLogger(__name__)

#: The chats whose agent is being built: a window that declares itself again asks for no second one.
_UNDER_WAY: set[tuple[str, str]] = set()
#: A message sent as its chat opens builds its own agent: a second build beside it would only slow both.
_AFTER_S = 0.3


class _Ready(Exception):
    """The agent is built and kept; the turn goes no further."""


async def make_agent_ready(authority: Any, session_id: str, sender: RpcCaller) -> None:
    """Builds the agent of a chat nobody has written in, as for a message from ``sender``. Never raises: the message
    builds its own, and says what is wrong."""

    key = (str(authority.profile_id), session_id)
    if key in _UNDER_WAY:
        return
    _UNDER_WAY.add(key)
    try:
        with part_of_loading():
            await _build(authority, session_id, sender)
    except _Ready:
        logger.debug("the agent of new chat %s is ready", session_id)
    except Exception:
        logger.debug("the agent of new chat %s was not built ahead", session_id, exc_info=True)
    finally:
        _UNDER_WAY.discard(key)


async def _build(authority: Any, session_id: str, sender: RpcCaller) -> None:
    from agent_runtime.upstream_doors import turn_before_its_message

    await asyncio.sleep(_AFTER_S)
    if not await asyncio.to_thread(_is_new, authority, session_id):
        return
    async with turn_before_its_message(authority, session_id) as turn_runner:
        if turn_runner is None:
            return
        _stop_at_its_agent(turn_runner, sender)
        try:
            await asyncio.to_thread(turn_runner.run_sync)
        finally:
            if session_id not in authority.sessions:  # deleted meanwhile: nobody comes for it
                turn_runner._runner._evict_cached_agent(turn_runner._ctx.session_key)


def _is_new(authority: Any, session_id: str) -> bool:
    """Whether the chat is an agent's and nobody has written in it: an opening alone is its agent's own."""
    from gateway.session_persistence import authority_persistence

    from agent_runtime.chats import chat_in
    from agent_runtime.turn_run.story_turn import opens_with_its_agent

    store = authority_persistence(authority)
    chat = chat_in(store, session_id)
    return (chat is not None and not chat.unstamped and bool(chat.instance_id)
            and (chat.root.get("message_count") or 0) <= opens_with_its_agent(chat)
            and not store.admissions.list(session_id=session_id, pending_only=False))


def _stop_at_its_agent(turn_runner: Any, sender: RpcCaller) -> None:
    """The turn tells its chat nothing, and ends before anything is set up to run in it."""

    def ready(agent: Any, *_args: Any, **_kwargs: Any) -> None:
        agent._eternia_ready = turn_runner.built_from, agent.max_iterations
        raise _Ready

    resolve = turn_runner._resolve_turn_agent

    def only_the_first(*args: Any) -> Any:
        # The message came first and ran while this waited for the chat: its agent is left alone.
        # Looked up, it would be thrown away: the chat holds more messages than when it was kept.
        if turn_runner._runner._agent_cache.get(turn_runner._ctx.session_key) is not None:
            raise _Ready
        return resolve(*args)

    turn_runner.made_ready_for = sender
    turn_runner._publish_execution = lambda *_args: False
    turn_runner._setup_stream_consumer = lambda _platform: (None, None, None, False)
    turn_runner._resolve_turn_agent = only_the_first
    turn_runner._wire_turn_agent_callbacks = ready


def built_from(ctx: Any, request: Any) -> str:
    """The settings a turn's agent is built from, as one digest: the gateway's own key names only some of them."""
    from hermes_cli.config import load_config_readonly

    # The chat keeps some of its settings from when it was made; the agent reads others in its profile.
    made = [ctx.user_config, load_config_readonly(), request.skip_context_files, request.skip_memory,
            request.max_iterations, request.cache_scope_id, request.chat_lane_defer_tools]
    return hashlib.sha256(json.dumps(made, sort_keys=True, default=str).encode()).hexdigest()


def settings_changed(agent: Any, now: str) -> bool:
    """Whether an agent made ready, and not written to yet, was built from other settings than the turn's."""
    ready = getattr(agent, "_eternia_ready", None)
    return ready is not None and ready[0] != now


def begin_ready_agent(agent: Any) -> None:
    """The first message of an agent made ready: what it took in when it was built, a while ago, is taken in now."""
    if (ready := getattr(agent, "_eternia_ready", None)) is None:
        return
    agent._eternia_ready = None
    # The gateway puts its own limit on an agent it kept. A chat's first reply has its agent's.
    agent.max_iterations = ready[1]
    agent.session_start = datetime.now()
    # MUTATION: leave it and test_what_is_changed_before_the_message_holds_for_it's agent does not know the new fact.
    if (memory := getattr(agent, "_memory_store", None)) is not None:
        memory.load_from_disk()
