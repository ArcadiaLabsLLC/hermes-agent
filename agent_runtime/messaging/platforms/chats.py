"""A chat somebody opened by writing to an agent's bot is that agent's and that account's from its first turn on.

Upstream makes it itself, one for each person, so nobody could stamp it when it was made (``chat_owner.stamp``).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from agent_runtime.messaging.platforms.bots import is_owner, read_bot
from agent_runtime.messaging.platforms.models import Platform

__layer__ = "stores"
__all__ = ["LABELS", "bot_chat_stamp", "with_a_guest"]

LABELS = {Platform.TELEGRAM: "Telegram", Platform.DISCORD: "Discord"}


def bot_chat_stamp(home: Path, source: Any) -> dict[str, str | None] | None:
    """What ``stamp_chat_owner`` is to be told of a new chat from ``source`` in the profile at ``home``; None when it
    came from no bot."""
    try:
        platform = Platform(source.platform.value)
    except (AttributeError, ValueError):
        return None
    if (bot := read_bot(home.name, platform)) is None:
        return None
    name = " ".join(str(source.user_name or source.user_id or "").split())[:60]
    return {"persona_instance_id": bot["persona_instance_id"], "client_scope": bot["client_scope"],
            "title": f"{LABELS[platform]} · {name}", "channel_source": platform.value, "channel_sender": name,
            "channel_key": str(source.chat_id)}


def with_a_guest(home: Path, chat: Mapping[str, Any]) -> bool:
    """Whether a chat was opened from an app by somebody who is not marked as the owner now, whoever writes in it."""
    # MUTATION: answer no and test_a_guest_only_talks reads files, memory and other chats.
    try:
        platform = Platform(chat["source"])
    except ValueError:
        return False
    return not is_owner(home.name, platform, chat.get("user_id"))
