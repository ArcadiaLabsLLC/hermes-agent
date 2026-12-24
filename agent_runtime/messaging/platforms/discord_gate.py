"""The gate at Discord's own intake: every event of its socket passes it as it came, before the library reads it.

The library keeps, fetches and hands on by itself, and upstream listens for messages, edits, threads, voice and buttons.
So the gate stands in the library's own table of readers: a new direct message or a press of somebody on the list goes
on to it, and nothing else that happens on Discord is read at all.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import sys
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from typing import Any

from agent_runtime.messaging.platforms.telegram_gate import TEXT_ONLY

__layer__ = "lanes"
__all__ = ["gate", "settled"]

logger = logging.getLogger(__name__)

_CONNECTION = frozenset({"READY", "RESUMED"})
_MESSAGE, _PRESS = "MESSAGE_CREATE", "INTERACTION_CREATE"
_passes: ContextVar[Callable[[str, Mapping[str, Any]], bool]] = ContextVar("eternia_discord_passes")


def settled(extra: dict[str, Any]) -> dict[str, Any]:
    """No commands on the bot, no look back at what came while it was away, no word to a proxy that is not the system's."""
    return {**{key: value for key, value in extra.items() if key != "proxy_url"}, "slash_commands": False,
            "missed_message_backfill": {"enabled": False}, "approval_mentions": False}


def _more_than_text(message: Mapping[str, Any]) -> bool:
    replied = message.get("referenced_message") or {}
    return not message.get("content") or any(
        one.get(key) for one in (message, replied) for key in ("attachments", "sticker_items", "message_snapshots", "poll"))


class _Commands:
    """``discord.ext.commands`` as upstream's adapter sees it: the client it makes is one behind the gate."""

    def __init__(self, module: Any) -> None:
        real = self._real = module.commands

        class Bot(real.Bot):
            def __init__(self, *args: Any, intents: Any, **how: Any) -> None:
                passes = _passes.get()  # none is set: no client
                # Direct messages alone: Discord then sends nothing of a server, its members or its voices.
                ours = type(intents).none()
                ours.dm_messages = True
                super().__init__(*args, intents=ours, **{**how, "allowed_mentions": module.discord.AllowedMentions.none()})
                readers = self._connection.parsers
                if not {_MESSAGE, _PRESS, *_CONNECTION} <= set(readers):
                    raise AttributeError("parsers")
                for event, read in list(readers.items()):
                    if event not in _CONNECTION:
                        readers[event] = functools.partial(_read, passes, event, read)

        self.Bot = Bot

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def _read(passes: Callable[[str, Mapping[str, Any]], bool], event: str, read: Callable[[Any], None], data: Any) -> None:
    try:
        through = passes(event, data)
    except Exception as exc:
        logger.warning("a Discord event could not be judged, so it is dropped: %s", type(exc).__name__)
        through = False
    # MUTATION: read it anyway and test_nobody_else's stranger, server and edit reach the model.
    if through:
        read(data)


def gate(adapter: Any, may: Callable[..., bool], refused: Callable[[Any, Any], None]) -> None:
    module, connect = sys.modules[type(adapter).__module__], adapter.connect
    for name in ("_is_allowed_user", "_refresh_live_gates", "_run_post_connect_initialization",
                 "_ensure_missed_message_backfill_task", "_current_gate_sets"):
        if not callable(getattr(adapter, name, None)):
            raise AttributeError(name)
    if not isinstance(module.commands, _Commands):
        module.commands = _Commands(module)
    answers: set[asyncio.Task[Any]] = set()

    def passes(event: str, data: Mapping[str, Any]) -> bool:
        if event not in (_MESSAGE, _PRESS) or data.get("guild_id"):
            return False
        who = data["author"] if event == _MESSAGE else data["user"]
        listed, owner = may(who["id"], "dm"), may(who["id"], "dm", owner=True)
        if event == _PRESS:
            # A button, not a command, a form or a menu; what the card offers is once and deny.
            # MUTATION: let anybody press and test_only_the_owner_presses's guest answers the approval.
            pressed = owner and data.get("type") == 3 and data["data"].get("component_type") == 2
            if pressed:  # upstream asks its own lists again who may answer
                adapter._allowed_user_ids = {str(who["id"])}
                adapter.config.extra["allow_admin_from"] = ["-", str(who["id"])]
            return pressed
        adapter._allowed_user_ids, adapter.config.extra["allow_admin_from"] = set(), ["-"]
        if who.get("bot") or data.get("webhook_id"):
            return False
        if not listed:
            refused(who["id"], who.get("global_name") or who.get("username") or "")
            return False
        if not owner and _more_than_text(data):
            task = asyncio.get_running_loop().create_task(adapter.send(str(data["channel_id"]), TEXT_ONLY))
            answers.add(task)
            task.add_done_callback(answers.discard)
            return False
        return True

    async def connect_behind_the_gate(**how: Any) -> bool:
        token = _passes.set(passes)
        try:
            return await connect(**how)
        finally:
            _passes.reset(token)

    async def nothing(*_args: Any) -> None:
        """No command is pushed to the bot."""

    adapter.connect = connect_behind_the_gate
    adapter._run_post_connect_initialization = nothing
    adapter._refresh_live_gates = lambda: None
    adapter._is_allowed_user = lambda user_id, _author=None, *, is_dm=False, **_how: bool(is_dm) and may(user_id, "dm")
    adapter._current_gate_sets = lambda: (adapter._allowed_user_ids, set())
