"""An agent's bot on a chat app: whose it is, whether it answers, and who may write to it.

One file per bot, ``store/messaging/bots/<profile>.<platform>.json``, read anew at every message, so a person who is
taken off is out at once. Whether the bots answer is one switch for all of an account's (owner, 2026-12-15), in
``store/messaging/switches.json``. A file that does not read lets nobody in. The bot's token is not here: it is in the agent
profile's own ``.env``, where Hermes keeps its other keys.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots, store_root
from agent_runtime.messaging.locations import messaging_bots_dir
from agent_runtime.messaging.platforms.models import MessagingRefused, Platform, Reason
from agent_runtime.vocabulary import hold_file_lock, read_json_dict, write_json_atomic

__layer__ = "stores"
__all__ = ["BOTS_ON_FILE", "admits", "all_bots", "answers", "change_bot", "change_switches", "in_profile", "is_owner",
           "note_refused", "note_whether_one_is_on", "one_keeps_answering", "read_bot",
           "read_switches", "refused_in_the_settings", "remove_bot"]

logger = logging.getLogger(__name__)

#: In the store's root, ``{"on": bool}``: Eternia starts this service by itself while a bot is to answer.
BOTS_ON_FILE = "bots_on.json"
#: How many people the owner is shown who wrote and were not let in, and how often one's row is written again.
REFUSED_MAX, REFUSED_AGAIN_S = 20, 60.0
_NEW = {"people": {}, "refused": {}}
_SWITCHES = ("on", "keep_answering")


def _is_a_name(profile: str) -> bool:
    return bool(profile) and roots.safe_path_token(profile) == profile


def _path(profile: str, platform: Platform) -> Path:
    if not _is_a_name(profile):
        raise MessagingRefused(Reason.INVALID, "profile")
    return messaging_bots_dir() / f"{profile}.{platform.value}.json"


def read_bot(profile: str, platform: Platform) -> dict[str, Any] | None:
    """The bot's record; None when there is none, or it does not read. A folder whose name is no profile's, as the
    default home ``.hermes``, has none."""
    # MUTATION: let it raise and test_the_default_home_has_no_bot reddens; a gateway of several profiles starts none.
    if not _is_a_name(profile):
        return None
    bot = read_json_dict(_path(profile, platform))
    whole = bot is not None and all(isinstance(bot.get(key), type(new)) for key, new in _NEW.items()) and "client_scope" in bot
    return bot if whole else None


def in_profile(home: Path, run: Callable[[], Any]) -> Any:
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    token = set_hermes_home_override(home)
    try:
        return run()
    finally:
        reset_hermes_home_override(token)


def refused_in_the_settings(home: Path) -> bool:
    """Whether a person switched messaging apps off in the profile's own ``config.yaml``: no bot goes past that.
    A bundle's own switch is laid over the settings in memory and stands in no file (``install_switches``)."""
    from hermes_cli.config import cfg_get, read_raw_config
    from utils import is_truthy_value

    # MUTATION: answer no and test_where_every_adapter_is_switched_off's bot runs against the person's own settings.
    return not is_truthy_value(cfg_get(in_profile(home, read_raw_config), "gateway", "platform_adapters", default=True), default=True)


def all_bots() -> list[dict[str, Any]]:
    folder = messaging_bots_dir()
    names = sorted(path.stem.rpartition(".") for path in folder.glob("*.json")) if folder.is_dir() else []
    known = {each.value for each in Platform}
    found = [read_bot(profile, Platform(app)) for profile, _dot, app in names if app in known]
    return [bot for bot in found if bot is not None]


def note_whether_one_is_on() -> None:
    """Keep :data:`BOTS_ON_FILE` true, for Eternia, which cannot ask while nothing runs here: never whose bot, or where."""
    now = {"on": any(read_switches(bot["client_scope"])["on"] for bot in all_bots())}
    path = store_root() / BOTS_ON_FILE
    # MUTATION: leave a call of this out and test_eternia_is_told_whether_a_bot_is_on reddens.
    if read_json_dict(path) != now:
        write_json_atomic(path, now)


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
    if make:
        note_whether_one_is_on()
    return bot


def remove_bot(profile: str, platform: Platform) -> None:
    _path(profile, platform).unlink(missing_ok=True)
    note_whether_one_is_on()


def one_keeps_answering() -> bool:
    """Whether a bot is to answer on without Eternia: the Hermes that Eternia started then stays when it quits."""
    return any(answers(bot, lambda: False) for bot in all_bots())


def _switches_path() -> Path:
    return messaging_bots_dir().parent / "switches.json"


def read_switches(account: str | None) -> dict[str, bool]:
    """Whether the account's bots answer, and whether they go on when Eternia is closed; both off until chosen."""
    held = (read_json_dict(_switches_path()) or {}).get(account or "")
    return {key: isinstance(held, dict) and held.get(key) is True for key in _SWITCHES}


def change_switches(account: str | None, changes: dict[str, bool]) -> dict[str, bool]:
    path = _switches_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with hold_file_lock(path.with_suffix(".lock"), timeout_seconds=10):
        now = {**read_switches(account), **changes}
        write_json_atomic(path, {**(read_json_dict(path) or {}), account or "": now})
    note_whether_one_is_on()
    return now


def answers(bot: dict[str, Any] | None, eternia_open: Callable[[], bool]) -> bool:
    """Whether the bot is to be connected now."""
    if bot is None or not (switches := read_switches(bot["client_scope"]))["on"]:
        return False
    # MUTATION: leave Eternia out and test_a_bot_stops_with_eternia's bot answers on.
    return switches["keep_answering"] or eternia_open()


def admits(profile: str | None, platform: Platform, user_id: Any, chat_type: Any, *, owner: bool = False) -> bool:
    """Whether this person may write to the bot, in a chat with it alone; ``owner``: whether they are marked as the
    owner of this Hermes. Whatever cannot be told is no."""
    try:
        bot = read_bot(profile or "", platform)
        on = bot is not None and read_switches(bot["client_scope"])["on"]
        person = bot["people"].get(str(user_id or "")) if on else None
        return str(chat_type or "") == "dm" and isinstance(person, dict) and (not owner or person.get("owner") is True)
    except Exception:
        logger.warning("who may write to a bot cannot be read; nobody is let in", exc_info=True)
        return False


def is_owner(profile: str, platform: Platform, user_id: Any) -> bool:
    """Whether they are marked as the owner of this Hermes, also while the bots are off. Whatever cannot be told is no."""
    try:
        person = (read_bot(profile, platform) or {"people": {}})["people"].get(str(user_id or ""))
        return isinstance(person, dict) and person.get("owner") is True
    except Exception:
        logger.warning("whether somebody is a bot's owner cannot be read; they are a guest", exc_info=True)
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
