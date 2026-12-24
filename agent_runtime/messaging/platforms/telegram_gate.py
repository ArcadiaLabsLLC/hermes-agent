"""The gate at Telegram's own intake: every update passes it before any of upstream's handlers sees it."""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

__layer__ = "lanes"
__all__ = ["gate", "settled"]

logger = logging.getLogger(__name__)

#: python-telegram-bot runs handler groups in order; upstream's start at 0, a plugin's may lie below.
_FIRST = -1_000_000
TEXT_ONLY = "I can only read text here."


def settled(extra: dict[str, Any]) -> dict[str, Any]:
    """The bot's token is in every request's address, so another server than Telegram's own is taken only on this
    computer (a stand-in to try it with)."""
    for key in ("base_url", "base_file_url"):
        if extra.get(key) and not _on_this_computer(str(extra[key])):
            raise ValueError(f"{key} names a server that is not on this computer")
    return {key: value for key, value in extra.items() if key not in ("webhook_url", "proxy_url")}


def _on_this_computer(address: str) -> bool:
    host = urlsplit(address).hostname or ""
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _more_than_text(message: Any) -> bool:
    replied = message.reply_to_message
    return message.text is None or (replied is not None and bool(replied.effective_attachment))


def gate(adapter: Any, may: Callable[..., bool], refused: Callable[[Any, Any], None]) -> None:
    register = adapter._register_handlers
    press = adapter._handle_exec_approval_callback
    for name in ("_register_command_menu", "_ensure_forum_commands"):
        if not callable(getattr(adapter, name, None)):
            raise AttributeError(name)

    async def nothing(*_args: Any) -> None:
        """No menu of commands is pushed to the bot."""

    def passes(update: Any) -> bool:
        message, press = update.message, update.callback_query
        chat, user = update.effective_chat, update.effective_user
        if (message is None and press is None) or chat is None or user is None or chat.type != "private":
            return False
        if not may(user.id, "dm"):
            if message is not None and not user.is_bot:
                refused(user.id, user.full_name)
            return False
        if press is None:
            return True
        kind, _colon, rest = str(press.data or "").partition(":")
        # An answer to the agent's question, or the owner's to an approval. No other button does anything.
        # MUTATION: let any choice through and test_only_the_owner_answers_an_approval's "always" is kept for good.
        if kind == "ea" and rest.partition(":")[0] in ("once", "deny") and may(user.id, "dm", owner=True):
            return True
        return kind == "cl"

    async def answers(query: Any, *args: Any) -> None:
        """Upstream asks its own list again who may answer: the owner who was let through is on it for this press."""
        adapter.config.extra["allow_admin_from"] = ["-", str(query.from_user.id)]
        try:
            await press(query, *args)
        finally:
            adapter.config.extra["allow_admin_from"] = ["-"]

    async def first(update: Any, _context: Any) -> None:
        from telegram.ext import ApplicationHandlerStop

        try:
            through = passes(update)
            # MUTATION: let it through and test_a_guest_only_talks's picture is fetched.
            # Upstream saves what comes with a message on this computer, and names the place to the agent.
            if through and update.message is not None and not may(update.effective_user.id, "dm", owner=True) and (
                    _more_than_text(update.message)):
                through = False
                await adapter.send(str(update.effective_chat.id), TEXT_ONLY)
        except Exception as exc:  # raised on, the library would go on to upstream's handlers
            logger.warning("a Telegram update could not be judged, so it is dropped: %s", type(exc).__name__)
            through = False
        if not through:
            raise ApplicationHandlerStop

    def register_behind_the_gate(app: Any) -> None:
        from telegram import Update
        from telegram.ext import TypeHandler

        app.add_handler(TypeHandler(Update, first, block=True), group=_FIRST)
        register(app)

    adapter._register_command_menu = adapter._ensure_forum_commands = nothing
    adapter._handle_exec_approval_callback = answers
    adapter._register_handlers = register_behind_the_gate
