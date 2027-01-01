"""Whether the Eternia this store last heard of is gone. Whether one is open asks for a live serve too, which the serve
knows (``serve.lifecycle.eternia_open``).

Read from the file the watchdog keeps (:mod:`.watchdog`), so any process on the store can ask.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.launcher_supervision import policy
from agent_runtime.launcher_supervision.locations import launcher_supervision_state_path
from agent_runtime.vocabulary import parent_watch, read_json_dict

__layer__ = "lanes"

__all__ = ["eternia_is_gone"]


def eternia_is_gone() -> bool:
    """The last Eternia quit, or its process runs no more. One that closed for a game, or is owed another return, is not
    gone; and where none ever told its process nobody can say."""
    said = read_json_dict(launcher_supervision_state_path()) or {}
    beats, left = _process(said.get("last_beat")), _process(said.get("quit"))
    if beats is None:
        return False
    # MUTATION: skip the Quit and test_a_bot_stops_with_eternia's service keeps the bot on.
    if left is not None and policy.same_process(left, beats):
        return True
    if said.get("owed_return"):
        return False
    running = parent_watch.process_create_time(beats[0])
    return running is None or not policy.same_process(beats, (beats[0], running))


def _process(row: Any) -> tuple[int, float | None] | None:
    if not isinstance(row, dict) or not isinstance(row.get("pid"), int):
        return None
    created = row.get("created")
    return row["pid"], float(created) if isinstance(created, (int, float)) else None
