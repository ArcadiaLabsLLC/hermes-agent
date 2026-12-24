"""A chat somebody opened by writing to an agent's bot is that agent's and that account's from its first turn on.

Upstream makes it itself, one for each person, so nobody could stamp it when it was made (``chat_owner.stamp``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.messaging.platforms.bots import read_bot
from agent_runtime.messaging.platforms.models import Platform

__layer__ = "stores"
__all__ = ["LABELS", "bot_chat_stamp"]

LABELS = {Platform.TELEGRAM: "Telegram"}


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
