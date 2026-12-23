"""Which folder a chat works in: its short one (``locations.chat_folder``), or the one it already has.

Nothing is renamed, moved, merged or deleted: a chat from before the short names goes on in its old folder, with every
file and git worktree in it. Its agent's copy stood in that path, so a chat that had moved to another copy was given an
empty folder and left its files behind; the old one is found under every copy, by the chat's own whole id.

An id longer than 120 characters was cut in the old name, and then the folder can be another chat's. It is looked for
under the chat's present agent alone, and only for a chat older than the short names (:func:`note_short_names`): those
that shared a folder go on sharing it, and no later chat joins them.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from agent_runtime.chat_turn.locations import chat_folder, former_chat_folder, short_names_since_path

__layer__ = "stores"
__all__ = ["folder_of_chat", "note_short_names"]

_log = logging.getLogger(__name__)
#: ``{chat id: folder}`` last said in the log: a chat's folder is asked for twice in every turn.
_said: dict[str, Path] = {}


def note_short_names() -> None:
    """Write down once when the short names began here. The serve does it at its start, before a chat can be made."""

    path = short_names_since_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # MUTATION: open with "w" and test_no_later_chat_joins_a_shared_folder's chat becomes an old one.
        with open(path, "x", encoding="ascii") as handle:
            handle.write(repr(time.time()))
    except FileExistsError:
        pass


def folder_of_chat(instance_id: str, session_id: str) -> Path:
    """The folder chat *session_id*, held by agent copy *instance_id*, works in; perhaps not there yet. Of those that
    are there the first with anything in it: the short one, the present copy's, another copy's (the one last changed
    first). When all are empty, the first."""

    short, present = chat_folder(session_id), former_chat_folder(instance_id, session_id)
    if present.name == session_id:
        former = [present, *_under_other_copies(present)]
    else:
        # MUTATION: look under the other copies too and test_no_later_chat_joins_a_shared_folder reads another agent's files.
        # MUTATION: ask no age and test_no_later_chat_joins_a_shared_folder's chat works in the shared one.
        former = [present] if _is_older_than_the_short_names(session_id) else []
    there = [folder for folder in (short, *former) if folder.is_dir()]
    # MUTATION: take the first and test_an_empty_folder_gives_way_to_the_one_with_the_files works in the empty one.
    chosen = next((folder for folder in there if _has_an_entry(folder)), there[0] if there else short)
    # Also when the short one is taken over another: an older version, gone back to, gave the chat a folder of the old kind.
    if there not in ([], [short]) and _said.get(session_id) != chosen:
        _said[session_id] = chosen
        _log.info("chat %s works in %s; its folders here: %s", session_id, _named(chosen), ", ".join(map(_named, there)))
    return chosen


def _named(folder: Path) -> str:
    return f"{folder.parent.name}/{folder.name}"


def _under_other_copies(present: Path) -> list[Path]:
    """The chat's folders under every other agent copy, the one last changed first."""

    try:
        with os.scandir(present.parent.parent) as agents:
            folders = [Path(agent.path) / present.name for agent in agents
                       if agent.name != present.parent.name and agent.is_dir(follow_symlinks=False)]
        found = [(folder.stat().st_mtime, folder) for folder in folders if folder.is_dir() and not folder.is_symlink()]
    except OSError:
        return []
    return [folder for _changed, folder in sorted(found, reverse=True)]


def _has_an_entry(folder: Path) -> bool:
    try:
        with os.scandir(folder) as entries:
            return next(entries, None) is not None
    except OSError:  # one that does not read is not known to be empty
        return True


def _is_older_than_the_short_names(session_id: str) -> bool:
    """False when it is not known: a folder that may be another chat's is not taken on a guess."""

    from agent_runtime.chats import ChatNotFound, open_chat

    try:
        since = float(short_names_since_path().read_text(encoding="ascii"))
        with open_chat(session_id) as (chat, _):
            return float(chat.root["started_at"]) < since
    except (OSError, ValueError, KeyError, TypeError, ChatNotFound):
        return False
