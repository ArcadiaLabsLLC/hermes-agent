"""The files something on this computer runs, or takes commands from, without anyone asking an agent to: what an agent
without the shell may not write.

On a bundled install an agent's shell is off unless a person granted it (``withheld_toolsets``). Its file tools stay,
and with them it could leave a program where Hermes, the person's login or git picks it up. The namespace config guard
asks :func:`runs_by_itself` for each path such an agent's file tool writes, on the real path (symlinks followed).

Inside a Hermes home and the store only the folders an agent works in are open (:data:`OPEN_IN_A_HOME`,
:data:`OPEN_IN_THE_STORE`), so a folder Hermes gains later is closed. In the person's own home the well-known startup
places are named; login shell files and ``~/.ssh/config`` ask the person already (``agent.file_safety``). A project's
own code is open: it runs when a person or an agent with the shell runs it.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

__layer__ = "policy"
__all__ = ["runs_by_itself"]

#: Folders of a Hermes home whose files nothing runs: notes, skills (their scripts need the shell) and media.
OPEN_IN_A_HOME = frozenset({"skills", "memories", "shared", "characters", "pets", "price-watches", "image_cache",
                            "audio_cache", "document_cache", "plans", "notes", "workspace", "workspaces"})
#: Of ``cache/``: scratch files and media. Others hold programs (``cache/mcp-npx``) or lists Hermes loads code by.
OPEN_IN_THE_CACHE = frozenset({"scratch", "images", "audio", "videos", "documents", "screenshots", "web"})
_NOTE_SUFFIXES = (".md", ".txt")
#: Folders of the store an agent works in: its chats' folders, Work's checkouts and notes, and a course's checkout.
OPEN_IN_THE_STORE = frozenset({"chat_folders", "slot_worktrees", "work", "courses"})

#: Below the person's home: what runs at login or the next time a common program starts.
STARTS_FROM_HOME = (
    ".config/autostart", ".config/systemd", ".local/share/systemd", ".config/environment.d",
    ".local/share/applications", ".local/bin", "bin", ".local/lib", ".cargo", ".config/fish", ".config/git",
    ".gitconfig", ".bash_login", ".bash_logout", ".bash_aliases", ".zshenv", ".zlogin", ".zlogout", ".xprofile",
    ".xsession", ".xinitrc", ".pam_environment", ".vimrc", ".vim", ".config/nvim", ".emacs", ".emacs.d",
    ".config/emacs", ".tmux.conf", ".config/tmux", ".claude", ".codex", ".cursor", ".gemini",
    "library/launchagents", "library/python", "library/application support/code/user", ".config/code/user",
    "documents/powershell", "documents/windowspowershell", "appdata/roaming/microsoft/windows/start menu",
    "appdata/roaming/microsoft/windows/powershell", "appdata/roaming/python", "appdata/roaming/npm",
    "appdata/roaming/code/user", "appdata/local/programs", "applications",
)
#: Where programs are installed for every user, when this one may write there.
INSTALLED_PROGRAMS = ("/usr", "/opt", "/bin", "/sbin", "/lib", "/lib64", "/Applications", "/Library", "/var/spool/cron",
                      "c:/program files", "c:/program files (x86)", "c:/programdata", "c:/windows")


def _parts(path: Path | str) -> tuple[str, ...]:
    return tuple(part.casefold() for part in Path(path).parts)


def _below(path: tuple[str, ...], folder: Path | str) -> tuple[str, ...] | None:
    """The parts of *path* below *folder*, None when it is not inside. Case is ignored: a miss would open a file on a
    filesystem that ignores it."""

    base = _parts(folder)
    return path[len(base):] if base and path[:len(base)] == base else None


def _own_program() -> list[Path]:
    """This install's code, and the whole bundle around it when it is a packaged one."""

    root = Path(os.path.realpath(__file__)).parents[2]
    return [root, root.parent] if (root / ".hermes_build_sha").exists() else [root]


def _people_homes() -> set[str]:
    """The person's home, as this process, its commands and the operating system name it."""

    from hermes_constants import get_real_home, get_subprocess_home

    named = (os.path.expanduser("~"), get_real_home(), get_subprocess_home())
    return {os.path.realpath(home) for home in named if home}


def _open_in_a_home(rest: tuple[str, ...]) -> bool:
    if len(rest) > 2 and rest[0] == "profiles":
        rest = rest[2:]
    if rest[:1] == ("cache",):
        return len(rest) > 2 and rest[1] in OPEN_IN_THE_CACHE
    return bool(rest) and (rest[0] in OPEN_IN_A_HOME and len(rest) > 1
                           or len(rest) == 1 and rest[0].endswith(_NOTE_SUFFIXES))


def _open_in_the_store(rest: tuple[str, ...]) -> bool:
    """Its work folders, and a shared workspace's skills (``realm_sync/_clones/<realm>/realms/<realm>/skills``)."""
    return len(rest) > 1 and rest[0] in OPEN_IN_THE_STORE or (
        len(rest) > 6 and rest[0] == "realm_sync" and rest[3] == "realms" and rest[5] == "skills")


def runs_by_itself(path: Path | str, homes: Iterable[Path], store: Path | None, *, elsewhere: bool = False) -> str | None:
    """Why something would run what is written at *path*, in words, or None. *homes*: every Hermes root of this
    computer user; *store*: the agent runtime's own folder; *elsewhere*: the path may be another computer's (an MCP
    server's), so only places that are surely this one's count."""

    real = _parts(os.path.realpath(path))
    if ".git" in real or ".hg" in real:
        return "inside a repository's own .git folder, whose hooks and settings run commands"
    in_store = None if store is None else _below(real, os.path.realpath(store))
    if in_store is not None:
        return None if _open_in_the_store(in_store) else "one of Eternia's own files"
    for home in homes:
        if (rest := _below(real, home)) is not None:
            # MUTATION: answer None and test_nothing_that_runs_by_itself_can_be_written_and_no_agent_grants_itself reddens.
            return None if _open_in_a_home(rest) else "in a Hermes folder that holds settings and code"
    for program in _own_program():
        if _below(real, program) is not None:
            return "part of the program Eternia runs"
    for home in _people_homes():
        if (rest := _below(real, home)) is not None and any(
                rest[:len(start)] == start for start in map(_parts, STARTS_FROM_HOME)):
            return "a place this computer starts programs or takes commands from"
    if not elsewhere and any(_below(real, folder) is not None for folder in INSTALLED_PROGRAMS):
        return "a folder of installed programs"
    return None
