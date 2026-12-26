"""The signed-in Eternia account's name, for the ``{user}`` placeholder in an agent's prompt text.

RT-BUNDLED-NEKO-USER-INJECTOR (owner 2026-11-18: "in the soul or profile md data we can put {user} and it will
take the eternia account profiles name instead of hardcoding Tony or a name"). Review w1118a.60 D1: the file
name and its key are a contract between two repositories, and THIS module owns both
(:data:`ACCOUNT_PROFILE_FILENAME`, :data:`DISPLAY_NAME_KEY`). Eternia's writer (EterniaLauncher row
``MC-AGENT-TEXT-KNOWS-THE-ACCOUNT-NAME``) reads them from a mirror generated out of this source
(EterniaLauncher ``tool/test_quality/hermes_mirrors.json``), never a hand copy.

Contract: Eternia writes ``<namespace root>/account_profile.json`` as ``{"display_name": "<name>"}`` while an
account's namespace is active, and at sign-out or another account's sign-in as ``{"signed_in": false}``
(:func:`account_signed_out`, :func:`account_said_to_be_out`). The runtime only reads it, the name at turn time: the first line of the name,
trimmed and capped, else :data:`FALLBACK_NAME` (missing, empty, unreadable or malformed file, or no namespace at
all — the base root belongs to no account).

Every prompt-text reader fills through :func:`fill_user`; none reads the file itself. The stored text keeps
the literal ``{user}``: a SOUL published to a team repository carries the placeholder, never a name.

Security (D1): the file never leaves the machine. It sits at the namespace root, outside every profile home
realm and team sync read from, and ``hermes backup`` leaves it out (:data:`ACCOUNT_PROFILE_FILENAME` in
``hermes_cli/backup.py``'s root exclusions).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping
from pathlib import Path

from agent_runtime.vocabulary import register_process_state

__layer__ = "models"
__all__ = [
    "ACCOUNT_PROFILE_FILENAME",
    "DISPLAY_NAME_KEY",
    "FALLBACK_NAME",
    "MAX_NAME_CHARS",
    "SIGNED_IN_KEY",
    "USER_PLACEHOLDER",
    "account_display_name",
    "account_profile_path",
    "account_said_to_be_out",
    "account_signed_out",
    "fill_user",
]

#: The file Eternia writes at the namespace root (mirrored to Eternia).
ACCOUNT_PROFILE_FILENAME = "account_profile.json"
#: Its key for the name (mirrored to Eternia).
DISPLAY_NAME_KEY = "display_name"
#: Its key that says false once the account left this computer's Eternia (mirrored to Eternia).
SIGNED_IN_KEY = "signed_in"
#: The exact token an agent's SOUL or profile text says.
USER_PLACEHOLDER = "{user}"
#: What ``{user}`` becomes when no account name is known.
FALLBACK_NAME = "the user"
#: A name is a name: a longer value is cut, so the file can never carry a prompt into the turn.
MAX_NAME_CHARS = 80


def account_profile_path(env: Mapping[str, str] | None = None) -> Path | None:
    """``<namespace root>/account_profile.json`` for this process, or None on the base root."""

    from agent_runtime.install_roots import NamespaceRefused, layout, namespace_stamp

    source = os.environ if env is None else env
    ns_id = namespace_stamp(source)
    if not ns_id:
        return None
    try:
        return layout(ns_id, source, long_paths=True).root / ACCOUNT_PROFILE_FILENAME
    except NamespaceRefused:
        return None


def account_display_name(env: Mapping[str, str] | None = None) -> str:
    """The account's name: one trimmed line of ``display_name``, else :data:`FALLBACK_NAME`. Never raises."""

    try:
        path = account_profile_path(env)
        if path is None:
            return FALLBACK_NAME
        record = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RuntimeError):
        return FALLBACK_NAME
    value = record.get(DISPLAY_NAME_KEY) if isinstance(record, dict) else None
    if not isinstance(value, str):
        return FALLBACK_NAME
    lines = value.strip().splitlines()
    name = lines[0].strip()[:MAX_NAME_CHARS].strip() if lines else ""
    return name or FALLBACK_NAME


def account_signed_out(env: Mapping[str, str] | None = None) -> bool:
    """Whether the account whose namespace this is left Eternia on this computer. No file, as an older Eternia, a phone or
    an account without a name leaves it, says nothing of the kind; one that cannot be read may."""

    path = account_profile_path(env)
    if path is None:
        return False
    for wait in (0.05, 0.15, None):
        try:
            record = json.loads(path.read_text(encoding="utf-8-sig"))
            break
        except FileNotFoundError:
            return False
        except ValueError:
            return True
        except OSError:  # on Windows also for the moment in which Eternia puts the new file in its place
            # MUTATION: answer at the first and test_a_run_ends_with_its_account's last case is refused.
            if wait is None:
                return True
            time.sleep(wait)
    return not isinstance(record, dict) or record.get(SIGNED_IN_KEY, True) is not True


#: File -> the stamp it was last read under, and whether it said that the account is out.
_SAID: dict[str, tuple[tuple[int, int, int], bool]] = {}

register_process_state(__name__, _SAID.clear, holds=("_SAID",))


def account_said_to_be_out(env: Mapping[str, str] | None = None) -> bool:
    """Whether Eternia said that this account is out: what a paired caller is asked at each call and each push, so it
    costs one ``stat`` and the file is read again only when it changed.

    Unlike :func:`account_signed_out`, which stops an agent at any doubt, this is True on the plain word alone. A file
    that is there and cannot be read leaves what it said last, or every write of it would throw all devices out."""

    path = account_profile_path(env)
    if path is None:
        return False
    held = _SAID.get(str(path))
    try:
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        if held is not None and held[0] == stamp:
            return held[1]
        # The stamp is older than the read, so a write in between is read again at the next ask.
        record = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        # MUTATION: answer True, or False, and test_only_a_file_that_says_so_signs_the_devices_out reddens.
        return held is not None and held[1]
    out = isinstance(record, dict) and record.get(SIGNED_IN_KEY) is False
    _SAID[str(path)] = (stamp, out)
    return out


def fill_user(text: str | None, env: Mapping[str, str] | None = None) -> str | None:
    """``text`` with every exact ``{user}`` replaced by the account's name; ``{users}`` / ``{ user }`` stay."""

    if not text or USER_PLACEHOLDER not in text:
        return text
    return text.replace(USER_PLACEHOLDER, account_display_name(env))
