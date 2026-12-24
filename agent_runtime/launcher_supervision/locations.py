"""Where the console keeps its launcher supervision files under the store root: the relaunch budget,
the owed return, the Quit and the last beat (``launcher_supervision/state.json``), the Quit Eternia left while no link
stood (``launcher_supervision/quit.json``) and one record per watched game (``launcher_supervision/games/``).
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "launcher_quit_note_path",
    "launcher_supervision_games_dir",
    "launcher_supervision_state_path",
]


def launcher_supervision_state_path() -> Path:
    """The harness's supervision record of its launcher (``agent_runtime/launcher_supervision/``):
    the relaunch budget, the return it owes and the process that quit, so a harness restart forgets none of
    them, and the last beat it acted on."""
    return install_roots.store_root() / "launcher_supervision" / "state.json"


def launcher_quit_note_path() -> Path:
    """Written by Eternia as a person quits it and Hermes does not answer (``contract.QuitNote``); deleted here."""
    return install_roots.store_root() / "launcher_supervision" / "quit.json"


def launcher_supervision_games_dir() -> Path:
    """One record per game the harness watched for its launcher
    (``agent_runtime/launcher_supervision/game_watch.py``), kept until the play-session handback."""
    return install_roots.store_root() / "launcher_supervision" / "games"
