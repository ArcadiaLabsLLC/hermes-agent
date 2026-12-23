"""Says at once that Windows runs nothing in a folder, instead of upstream's 14 s of tries and "[WinError 267] The
directory name is invalid".

Upstream starts a shell in the agent's folder for each of these tools, and Windows starts no program in a folder whose
path is longer than ``PROGRAM_FOLDER_CHARS``, with long paths on too. A chat from before the short folders can have one.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import PROGRAM_FOLDER_CHARS, store_root
from agent_runtime.tool_guards.flutter_build_guard import folder_of_call

__layer__ = "policy"
__all__ = ["long_folder_refusal"]

_NEED_A_SHELL = frozenset({"terminal", "read_file", "write_file", "patch", "search_files", "execute_code"})


def long_folder_refusal(tool_name: Any, args: Any, task_id: str = "") -> str | None:
    """Why the call cannot run in the folder it would run in, with what helps; None when it can."""

    if sys.platform != "win32" or tool_name not in _NEED_A_SHELL:
        return None
    folder = os.path.abspath(folder_of_call(args if isinstance(args, dict) else {}, task_id))
    # MUTATION: allow one more and test_windows_runs_nothing_in_a_folder_too_deep's 259 characters pass.
    if len(folder) <= PROGRAM_FOLDER_CHARS:
        return None
    helps = ("A new chat with this agent gets a short folder; this chat's files stay where they are."
             if Path(folder).is_relative_to(store_root()) else "Move this folder to a place with a shorter path.")
    return (f"Nothing was run: this folder's path has {len(folder)} characters, and Windows starts no program in one "
            f"with more than {PROGRAM_FOLDER_CHARS}. {helps} Tell the person this; trying again does not help. {folder}")
