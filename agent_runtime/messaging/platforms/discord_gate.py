"""The gate at Discord's own intake: a direct message, or a press in one, passes it before upstream's handlers see it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from agent_runtime.messaging.platforms.telegram_gate import TEXT_ONLY

__layer__ = "lanes"
__all__ = ["gate", "settled"]

logger = logging.getLogger(__name__)


def settled(extra: dict[str, Any]) -> dict[str, Any]:
    return {**extra, "allow_bots": "none"}


def _more_than_text(message: Any) -> bool:
    replied = getattr(message.reference, "resolved", None)
    return bool(message.attachments or message.stickers or getattr(message, "message_snapshots", None)
                or getattr(replied, "attachments", None))


def gate(adapter: Any, may: Callable[..., bool], refused: Callable[[Any, Any], None]) -> None:
    take, send = adapter._dispatch_discord_message, adapter._send_prompt
    for name in ("_is_allowed_user", "_missed_message_backfill_enabled", "_run_post_connect_initialization",
                 "_on_platform_message_edit", "_on_platform_message_delete", "_on_platform_thread_create",
                 "_on_platform_raw_thread_update", "_on_platform_thread_update"):
        if not callable(getattr(adapter, name, None)):
            raise AttributeError(name)

    async def nothing(*_args: Any) -> None:
        """No menu of commands is pushed to the bot, and what happens in a server is not the agent's."""

    async def dispatch(message: Any) -> bool:
        from discord import DMChannel

        who = message.author
        try:
            # By the chat itself: a message of a server the library has not loaded yet names no server.
            # MUTATION: ask ``message.guild`` instead and the bot opens a thread there.
            if not isinstance(message.channel, DMChannel) or who.bot or message.webhook_id is not None:
                return False
            if not may(who.id, "dm"):
                refused(who.id, who.display_name)
                return False
            # Upstream saves what comes with a message on this computer, and names the place to the agent.
            # MUTATION: let it through and test_it_answers_the_people_let_in_alone's guest's picture is fetched.
            if _more_than_text(message) and not may(who.id, "dm", owner=True):
                await adapter.send(str(message.channel.id), TEXT_ONLY)
                return False
        except Exception as exc:
            logger.warning("a Discord message could not be judged, so it is dropped: %s", type(exc).__name__)
            return False
        return await take(message)

    async def send_prompt(chat_id: str, metadata: Any, build: Callable[..., Any], **how: Any) -> Any:
        def gated(channel: Any) -> tuple[Any, Any]:
            kwargs, view = build(channel)
            if view is None:
                return kwargs, view
            an_approval = hasattr(view, "approval_extra")

            def answers(press: Any) -> bool:
                # MUTATION: leave ``owner`` out and test_only_the_owner_approves's person who is no owner any more does.
                return press.guild_id is None and may(press.user.id, "dm", owner=an_approval)

            async def first(press: Any) -> bool:
                """Upstream asks its own list again who may answer: the owner who was let through is on it for this card."""
                if not answers(press):
                    return False
                if an_approval:
                    view.approval_extra = {**(view.approval_extra or {}), "allow_admin_from": ["-", str(press.user.id)]}
                return True

            view._check_auth, view.interaction_check = answers, first
            return kwargs, view
        return await send(chat_id, metadata, gated, **how)

    # Upstream's own list for a message; the gate asked the record already, and the gateway asks it once more.
    adapter._is_allowed_user = lambda user_id, *_a, is_dm=False, **_k: is_dm and may(user_id, "dm")
    adapter._slash_commands = False
    adapter._missed_message_backfill_enabled = lambda: False
    adapter._run_post_connect_initialization = nothing
    for name in ("message_edit", "message_delete", "thread_create", "raw_thread_update", "thread_update"):
        setattr(adapter, f"_on_platform_{name}", nothing)
    adapter._send_prompt, adapter._dispatch_discord_message = send_prompt, dispatch
