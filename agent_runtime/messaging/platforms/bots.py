"""An agent's bot on a chat app: whose it is, whether it answers, and who may write to it.

One file per bot, ``store/messaging/bots/<profile>.<platform>.json``, read anew at every message, so a person who is
taken off is out at once. A file that does not read lets nobody in. The bot's token is not here: it is in the agent
profile's own ``.env``, where Hermes keeps its other keys.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.messaging.locations import messaging_bots_dir
from agent_runtime.messaging.platforms.models import MessagingRefused, Platform, Reason
from agent_runtime.vocabulary import hold_file_lock, read_json_dict, write_json_atomic

__layer__ = "stores"
__all__ = ["admits", "all_bots", "answers", "change_bot", "note_refused", "read_bot", "remove_bot"]

logger = logging.getLogger(__name__)

#: How many people the owner is shown who wrote and were not let in, and how often one's row is written again.
REFUSED_MAX, REFUSED_AGAIN_S = 20, 60.0
_NEW = {"on": False, "keep_answering": False, "people": {}, "refused": {}}


def _path(profile: str, platform: Platform) -> Path:
    if not profile or roots.safe_path_token(profile) != profile:
        raise MessagingRefused(Reason.INVALID, "profile")
    return messaging_bots_dir() / f"{profile}.{platform.value}.json"


def read_bot(profile: str, platform: Platform) -> dict[str, Any] | None:
    """The bot's record; None when there is none, or it does not read."""
    bot = read_json_dict(_path(profile, platform))
    whole = bot is not None and all(isinstance(bot.get(key), type(new)) for key, new in _NEW.items())
    return bot if whole else None


def all_bots() -> list[dict[str, Any]]:
    folder = messaging_bots_dir()
    names = sorted(path.stem.rpartition(".") for path in folder.glob("*.json")) if folder.is_dir() else []
    known = {each.value for each in Platform}
    found = [read_bot(profile, Platform(app)) for profile, _dot, app in names if app in known]
    return [bot for bot in found if bot is not None]


def change_bot(profile: str, platform: Platform, change: Callable[[dict[str, Any]], None],
               *, make: bool = False) -> dict[str, Any]:
    """``change`` applied to the record under its lock; ``make``: a new one when there is none."""
    path = _path(profile, platform)
    path.parent.mkdir(parents=True, exist_ok=True)
    with hold_file_lock(path.with_suffix(".lock"), timeout_seconds=10):
        bot = read_bot(profile, platform)
        if bot is None:
            if not make:
                raise MessagingRefused(Reason.INVALID, "bot")
            bot = {"profile": profile, "platform": platform.value, **{key: type(new)(new) for key, new in _NEW.items()}}
        change(bot)
        write_json_atomic(path, bot)
        return bot


def remove_bot(profile: str, platform: Platform) -> None:
    _path(profile, platform).unlink(missing_ok=True)


def answers(bot: dict[str, Any] | None, *, eternia_open: bool) -> bool:
    """Whether the bot is to be connected now."""
    # MUTATION: leave the second half out and test_a_bot_stops_with_eternia's bot answers on.
    return bot is not None and bot["on"] is True and (eternia_open or bot["keep_answering"] is True)


def admits(profile: str | None, platform: Platform, user_id: Any, chat_type: Any, *, owner: bool = False) -> bool:
    """Whether this person may write to the bot, in a chat with it alone; ``owner``: whether they are marked as the
    owner of this Hermes. Whatever cannot be told is no."""
    try:
        bot = read_bot(profile or "", platform)
        person = bot["people"].get(str(user_id or "")) if bot is not None and bot["on"] is True else None
        return str(chat_type or "") == "dm" and isinstance(person, dict) and (not owner or person.get("owner") is True)
    except Exception:
        logger.warning("who may write to a bot cannot be read; nobody is let in", exc_info=True)
        return False


def note_refused(profile: str, platform: Platform, user_id: Any, name: Any) -> None:
    """Someone wrote who may not: kept for the owner to let in, by id and name, never with their words."""
    who, now = str(user_id or ""), time.time()
    if not who:
        return
    try:
        bot = read_bot(profile, platform)
        if bot is None or who in bot["people"] or now - bot["refused"].get(who, {}).get("at", 0) < REFUSED_AGAIN_S:
            return

        def note(bot: dict[str, Any]) -> None:
            bot["refused"][who] = {"name": " ".join(str(name or "").split())[:80], "at": now}
            latest = sorted(bot["refused"].items(), key=lambda row: row[1]["at"])[-REFUSED_MAX:]
            bot["refused"] = dict(latest)

        change_bot(profile, platform, note)
    except Exception:
        logger.warning("a refused sender could not be noted", exc_info=True)
