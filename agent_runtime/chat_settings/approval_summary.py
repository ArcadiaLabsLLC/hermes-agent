"""What a step that waits for a person does, in plain words worked out by rule from its command.

A command a rule covers whole has one sentence of its own: one program, every word of it understood, flagged for what the
sentence says and for nothing more. Any other (two joined, a script, a pattern, a variable) is told by what it was flagged
for, never as all it does: the check names the first thing it finds. A flag nobody wrote words for has none, and the
person reads its own name.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable, Mapping
from typing import Any

__layer__ = "models"
__all__ = ["approval_summary", "prompt_extra"]

#: Letters, digits and what a plain name, path or option is written with. All else may join, expand or quote a command.
_PLAIN = re.compile(r"[\w ./:@=+,~'\"-]+")
_NAMES_MAX = 4


def approval_summary(command: str | None, description: str | None) -> str | None:
    if not command:
        return None
    return _whole_sentence(command, description) or _flagged_words(description)


def _flagged_words(description: str | None) -> str | None:
    """What every flag of *description* says; None when one has no words here: the others would sound milder."""
    does = [_FLAGGED.get(flag.strip()) for flag in (description or "").split(";")]
    if None in does:
        return None
    first, *more = dict.fromkeys(does)
    # MUTATION: leave out that it may do more and test_a_step_no_rule_covers_whole_is_told_by_what_it_was_flagged_for
    # tells a delete with a download behind it as a delete.
    return " ".join([f"This command {first}.", *(f"It also {one}." for one in more),
                     "It may do more than that. Read all of it before you allow it."])


def _whole_sentence(command: str, description: str | None) -> str | None:
    # MUTATION: drop this and test_a_step_no_rule_covers_whole_is_told_by_what_it_was_flagged_for's joined commands are
    # told by their first half.
    if not _PLAIN.fullmatch(command):
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    for start, flagged_as, sentence in _RULES:
        if tuple(words[:len(start)]) == start and (description or "").strip() in flagged_as:
            return sentence(words[len(start):])
    return None


def prompt_extra(prompt: Mapping[str, Any]) -> dict[str, str] | None:
    """What a chat is told of a waiting approval beyond upstream's own closed ``approval.request``, joined to it by
    ``prompt_id``. Read from the masked command, as the list of approvals reads it: the sentence holds what is shown."""
    summary = approval_summary(prompt.get("command"), prompt.get("description")) if prompt.get("kind") == "approval" else None
    return {"prompt_id": prompt["prompt_id"], "summary": summary} if summary else None


def _names_told(names: list[str]) -> str | None:
    """The names as a sentence lists them; None for one that does not say by itself what it is."""
    if not 0 < len(names) <= _NAMES_MAX or any(
            name.startswith(("-", "+", "=")) or not name.strip() or {".", ".."} & set(name.split("/")) for name in names):
        return None
    # MUTATION: leave the quotes out and test_a_step_a_rule_covers_whole_is_told_in_one_sentence reads two folders in one.
    told = ["your home folder" if name in ("~", "~/") else f'"{name}"' if re.search(r"[ ,]", name) else name for name in names]
    return told[0] if len(told) == 1 else f"{', '.join(told[:-1])} and {told[-1]}"


def _options(words: list[str], known: dict[str, str]) -> tuple[set[str], list[str]] | None:
    """The options, each by its one letter, and the other words; None when one is not *known*."""
    given, rest = set(), []
    for word in words:
        if word.startswith("--"):
            letters = known.get(word, "?")
        elif word.startswith("-"):
            letters = word[1:] or "?"
        else:
            rest.append(word)
            continue
        if not set(letters) <= set(known.values()):
            return None
        given |= set(letters)
    return given, rest


def _delete_sentence(words: list[str]) -> str | None:
    read = _options(words, {"--recursive": "r", "-R": "R", "--force": "f", "--verbose": "v"})
    named = _names_told(read[1]) if read else None
    if named is None:
        return None
    inside = f", with everything in {'it' if len(read[1]) == 1 else 'them'}" if read[0] & {"r", "R"} else ""
    return f"Deletes {named} for good{inside}."


def _reset_sentence(words: list[str]) -> str | None:
    if not words:
        return "Throws away every change in this checkout that is not committed."
    named = _names_told(words) if len(words) == 1 else None
    return named and (f"Moves this branch to {named}: commits after it leave the branch, and changes that are not "
                      "committed are lost.")


def _clean_sentence(words: list[str]) -> str | None:
    read = _options(words, {"--force": "f", "-d": "d", "-x": "x"})
    if read is None or read[1] or "f" not in read[0]:
        return None
    what = "every file and folder" if "d" in read[0] else "every file"
    return f"Deletes {what} here that git does not track{', ignored ones too' if 'x' in read[0] else ''}."


def _push_sentence(words: list[str]) -> str | None:
    read = _options(words, {"--force": "f"})
    # Without both names git's settings say which branches it is.
    if read is None or "f" not in read[0] or len(read[1]) != 2 or _names_told(read[1]) is None or ":" in read[1][1] \
            or read[1][1] == "HEAD":
        return None
    return f"Overwrites the branch {read[1][1]} on {read[1][0]}: commits that are only there are lost."


def _branch_sentence(words: list[str]) -> str | None:
    named = _names_told(words)
    return named and f"Deletes the git branch {named}, with the commits that are nowhere else."


_FORCE_PUSH = {"git force push (rewrites remote history)", "git force push short flag (rewrites remote history)"}
#: How the command starts, all it may have been flagged as, and its sentence from the words that follow.
_RULES: tuple[tuple[tuple[str, ...], set[str], Callable[[list[str]], str | None]], ...] = (
    (("rm",), {"recursive delete", "recursive delete (long flag)", "recursive delete (flags after operands)",
               "delete in root path"}, _delete_sentence),
    (("git", "reset", "--hard"), {"git reset --hard (destroys uncommitted changes)"}, _reset_sentence),
    (("git", "clean"), {"git clean with force (deletes untracked files)"}, _clean_sentence),
    (("git", "push"), _FORCE_PUSH, _push_sentence),
    (("git", "branch", "-D"), {"git branch force delete"}, _branch_sentence),
)

#: What a flagged command does -> the check's own names for it (``approval.detection.patterns``). Never milder than the
#: name; one that is hard to say truly stays out, and its own name is shown.
_SAID: dict[str, tuple[str, ...]] = {
    "deletes files for good": (
        "delete in root path", "recursive delete", "recursive delete (long flag)",
        "recursive delete (flags after operands)", "Windows cmd destructive delete",
        "Windows PowerShell destructive delete", "Windows PowerShell destructive delete (later in the script)",
        "PowerShell destructive delete (Remove-Item)", "PowerShell destructive delete (alias after pipe)",
        "Windows destructive delete (recursive/quiet switch)", "xargs with rm", "find -exec/-execdir rm", "find -delete"),
    "erases a whole disk or drive": (
        "format filesystem", "format filesystem (Format-Volume)", "wipe disk (Clear-Disk)", "format drive (format.com)"),
    "writes straight to a disk, which can erase all of it": ("write to block device",),
    "changes how a disk is divided, which can erase all of it": ("disk partitioning (diskpart)",),
    "copies raw data, which can overwrite a whole disk": ("disk copy",),
    "deletes backups of this computer": (
        "delete volume shadow copies (vssadmin)", "delete volume shadow copies (wmic)", "delete backups (wbadmin)"),
    "deletes a whole database or one of its tables": ("SQL DROP",),
    "deletes every row of a database table": ("SQL DELETE without WHERE", "SQL TRUNCATE"),
    "changes how this computer starts": ("modify boot configuration (bcdedit /set)",),
    "deletes settings from the Windows registry": (
        "registry delete (reg delete)", "registry value delete (Remove-ItemProperty -Force)"),
    "changes the Windows registry": (
        "registry write (reg add/import/copy/restore/load/unload)", "registry write (regedit /s silent .reg import)",
        "registry write (sp/ni/Set-Item/New-Item on a registry path)",
        "registry write (setx persistent environment variable)",
        "registry value write (Set-ItemProperty / New-ItemProperty)"),
    "writes over system files of this computer": (
        "overwrite system config", "copy/move file into system config path", "in-place edit of system config",
        "in-place edit of system config (long flag)"),
    "writes over protected files of this computer: system files, keys, sign-ins or a whole disk": (
        "overwrite system file via tee", "overwrite system file via redirection",
        "copy/move file into sensitive credential/SSH/shell-rc path"),
    "changes files that hold keys or sign-ins, or that run whenever a terminal opens": (
        "in-place edit of sensitive credential/SSH/shell-rc path",
        "in-place edit of sensitive credential/SSH/shell-rc path (long flag)",
        "in-place edit of sensitive credential/SSH/shell-rc path (perl/ruby)"),
    "writes over a project's settings or passwords": (
        "overwrite project env/config via tee", "overwrite project env/config via redirection",
        "overwrite project env/config file"),
    "lets every user of this computer change files": (
        "world/other-writable permissions", "recursive world/other-writable (long flag)"),
    "gives every user of this computer access to files": ("grant Everyone access (icacls)",),
    "hands files over to the administrator (root)": ("recursive chown to root", "recursive chown to root (long flag)"),
    "can run with full administrator rights": (
        "sudo with privilege flag (stdin/askpass/shell/list)", "sudo with combined-flag privilege escalation"),
    "stops, restarts or switches off a service of this computer": (
        "stop/restart system service", "force stop service (Stop-Service -Force)"),
    "stops or deletes a service of this computer": ("stop/delete service (sc)",),
    "stops every program that is running": ("kill all processes",),
    "stops running programs by force, and what they had not saved is lost": (
        "force kill processes", "force kill processes (taskkill /F)", "force kill processes (Stop-Process -Force)",
        "force kill processes (killall -KILL)", "force kill processes (killall -s KILL)"),
    "stops every running program whose name fits a pattern": ("kill processes by regex (killall -r)",),
    "starts copies of itself until this computer stops responding": ("fork bomb",),
    "runs code straight from the internet": (
        "pipe remote content to shell", "execute remote script via process substitution",
        "execute remote content via command substitution", "pipe remote content to PowerShell (iwr | iex)",
        "execute remote content via Invoke-Expression", "execute a just-downloaded file"),
    "gives another computer control of this one": (
        "reverse shell via /dev/tcp or /dev/udp redirect", "reverse shell via netcat -e/-c",
        "reverse shell via socat EXEC:/SYSTEM:"),
    "runs code that is hidden from view": (
        "PowerShell encoded command execution", "pipe decoded content to shell (possible command obfuscation)",
        "pipe xxd-decoded content to shell (possible command obfuscation)",
        "pipe tr-transformed output to shell (possible command obfuscation)",
        "pipe openssl-decoded content to shell (possible command obfuscation)"),
    "holds invisible characters, which can hide what it does": (
        "invisible or bidirectional Unicode control character (possible obfuscation)",),
    "sends keys or passwords to another computer": (
        "upload a secret or credential file via curl/wget (possible exfiltration)",
        "pipe a credential file into a curl/wget upload (possible exfiltration)"),
    "asks this cloud computer for its own keys": ("cloud metadata endpoint access (instance credentials)",),
    "reads the keys or sign-ins that Hermes keeps": ("read the keys or sign-ins that Hermes keeps",),
    "deletes or moves what Hermes keeps, your chats and sign-ins included": (
        "delete/move/wipe Hermes home or session store",),
    "writes over what Hermes keeps, such as your chats and sign-ins": ("overwrite Hermes session/credential store",),
    "changes the chats that Hermes keeps": ("modify Hermes session store via sqlite3",),
    "changes the settings or keys of Hermes itself": (
        "in-place edit of Hermes config/env", "in-place edit of Hermes config/env (long flag)",
        "in-place edit of Hermes config/env (perl/ruby)"),
    "changes when Hermes asks you before it runs something": ("hermes config set approval settings",),
    "changes where Hermes sends your messages, or the key it uses there": (
        "hermes config set of a model's address, key or provider",),
    "stops or restarts Hermes, and every agent at work with it": (
        "stop/restart hermes gateway (kills running agents)", "hermes update (restarts gateway, kills running agents)",
        "stop/restart hermes launchd service (kills running agents)", "kill hermes/gateway process (self-termination)"),
    "stops or restarts containers": (
        "docker compose restart/stop/kill/down (container lifecycle)", "docker restart/stop/kill (container lifecycle)"),
    "deletes stopped containers and unused data": (
        "docker/podman container/system prune, podman system reset (deletes stopped containers and unused data)",),
    "deletes containers": ("docker/podman rm (container destruction)", "docker compose rm (container destruction)"),
    "deletes the data of containers for good": ("docker/podman volume rm/prune (volume data destruction)",),
    "throws away changes that are not committed": ("git reset --hard (destroys uncommitted changes)",),
    "deletes files that git does not track": ("git clean with force (deletes untracked files)",),
    "overwrites a branch on the server, and commits that are only there are lost": tuple(_FORCE_PUSH),
    "deletes a git branch, with the commits that are nowhere else": (
        "git branch force delete", "git branch force delete (long flags)",
        "git branch force delete (long flags, force-first)"),
    "uninstalls software": ("package manager uninstall",),
    "shuts down or restarts another computer": ("shut down or reboot a remote host (ssh)",),
}
_FLAGGED = {flag: does for does, flags in _SAID.items() for flag in flags}
