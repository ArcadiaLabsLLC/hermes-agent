"""Deletes a chat's own folder, with every file in it, after the person deleted the chat and said so.

Only folders ``locations`` names for this one chat, under the store root: never one a slot, an agent's profile or a run
pointed the chat at, never one cut names made two chats share, and nothing a link in it leads to.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.chat_turn.locations import chat_folder, files_to_delete, former_chat_folder

__layer__ = "stores"
__all__ = ["delete_chat_files", "files_go_with", "files_stay_of", "has_chat_files", "noted_chats"]

_log = logging.getLogger(__name__)


def has_chat_files(session_id: str) -> bool:
    """Whether :func:`delete_chat_files` would take a file, a folder or a link away. A folder that does not read
    counts: the person is asked about it."""

    try:
        return any(any(folder.iterdir()) for folder in _own_folders(session_id))
    except OSError:
        return True


def delete_chat_files(session_id: str) -> bool:
    """Delete the folders of chat *session_id* (its root's whole id). False when something of them is still there: a
    program may hold a file open, and the next start of the session owner tries again. The chat is gone by then, so
    this never raises."""

    left = False
    for folder in _own_folders(session_id):
        try:
            _delete_tree(folder)
        except OSError as exc:
            left = True
            _log.warning("a deleted chat's folder %s/%s is not wholly deleted: %s", folder.parent.name, folder.name,
                         type(exc).__name__)
    if not left:
        files_stay_of(session_id)
    return not left


def files_go_with(session_id: str) -> None:
    """Note before the chat's delete is written that its files go too: whoever is stopped in between leaves the note, and
    ``chat_binding.owner_chat_moves`` finishes it. Never raises: without a note the files go as long as nothing stops."""

    note = files_to_delete() / chat_folder(session_id).name
    try:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(session_id, encoding="utf-8")
    except OSError as exc:
        _log.warning("that a chat's files go with it is not noted: %s", type(exc).__name__)


def files_stay_of(session_id: str) -> None:
    """Take the note back: the files are gone, or they stay after all. Never raises."""

    try:
        (files_to_delete() / chat_folder(session_id).name).unlink(missing_ok=True)
    except OSError as exc:
        _log.warning("a note that a chat's files go is still there: %s", type(exc).__name__)


def noted_chats() -> list[str]:
    """The chats a note names. Never raises."""

    try:
        return [note.read_text(encoding="utf-8") for note in files_to_delete().iterdir()]
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as exc:
        _log.warning("which chats' files were to go could not be read: %s", type(exc).__name__)
        return []


def _own_folders(session_id: str) -> list[Path]:
    """Those that are there: the short one, and the one with the chat's whole id under any copy of its agent."""

    short, former = chat_folder(session_id), former_chat_folder("any", session_id)
    folders, parent = [short], short.parent.parent
    # MUTATION: ask nothing and test_a_folder_cut_names_share_is_kept deletes another chat's files.
    if former.name == session_id:
        try:
            folders += [copy / session_id for copy in parent.iterdir() if copy.name != short.parent.name]
        except OSError:
            pass
    # MUTATION: leave out ``_is_link`` and test_nothing_a_link_leads_to_is_deleted empties the project.
    return [folder for folder in folders
            if folder.is_dir() and not any(map(_is_link, (parent, folder.parent, folder)))]


def _is_link(path: Path) -> bool:
    """A symbolic link, or a Windows junction (``os.path.isjunction`` is 3.12's)."""

    seen = os.lstat(path)
    return stat.S_ISLNK(seen.st_mode) or bool(
        getattr(seen, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None))


def _delete_tree(folder: Path) -> None:
    """``shutil.rmtree``, which removes a link and not what it leads to, and read-only entries as well (git's objects on
    Windows). ``utils.files.rmtree_readonly`` changes the mode of what a link leads to, so it is not used."""

    def again(remove: Callable[[Any], Any], path: str, error: Any) -> None:
        error = error[1] if isinstance(error, tuple) else error
        if not isinstance(error, PermissionError):
            raise error
        for entry in (Path(path).parent, Path(path)):
            # The folder itself is as far up as this goes.
            if (entry == folder or folder in entry.parents) and not _is_link(entry):
                os.chmod(entry, os.lstat(entry).st_mode | stat.S_IWUSR | stat.S_IXUSR)
        remove(path)

    try:
        shutil.rmtree(folder, onexc=again)
    except TypeError:  # 3.11 knows ``onerror`` alone
        shutil.rmtree(folder, onerror=again)
