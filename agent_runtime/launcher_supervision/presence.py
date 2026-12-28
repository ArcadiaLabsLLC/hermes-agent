"""Whether Eternia is open: the one answer for whoever acts only while it is (an agent's bot, a run outside Eternia).

Read from the file the watchdog keeps (:mod:`.watchdog`), so any process on the store can ask.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.install_roots import store_root
from agent_runtime.launcher_supervision import policy
from agent_runtime.launcher_supervision.locations import launcher_supervision_state_path
from agent_runtime.vocabulary import parent_watch, read_json_dict

__layer__ = "lanes"

__all__ = ["eternia_is_open"]


def eternia_is_open() -> bool:
    """Whether a Hermes that serves Eternia runs on this store and its Eternia is not gone."""
    from agent_runtime.serve.registry.serve_listing import another_serve_is_live

    return not _is_gone(read_json_dict(launcher_supervision_state_path()) or {}) and another_serve_is_live(store_root())


def _is_gone(said: dict[str, Any]) -> bool:
    """The last Eternia quit, or its process runs no more. One that closed for a game, or is owed another return, is not
    gone; and where none ever told its process nobody can say."""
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
