"""A public turn asks you before it manages agents or reads the serve's secrets.

Row ``RT-PKG-A-REMOTE-REQUESTERS-AGENT-MANAGEMENT-AND-SECRET-READS-ASK-YOU-FIRST`` (owner yes 2026-12-20; owner
2026-12-20 again: your own signed-in devices count as you, and public-facing callers are their own feature). When
the turn running on this thread was started by someone who is not you (a peer install's agents, a channel bot:
``agent_runtime.serve.is_signed_in_user`` says no for its requester), two kinds of tool call are handed to
upstream's own approval guard instead of running at once:

- a ``harness`` verb that manages agents: create, retire, delete and the edit verbs on personas and their instances,
  an agent's profile, a realm's agents;
- a read that names ``serve_auth_token``, the runtime store or the install's credential files (``auth.json``,
  ``.env``), from the shell or the file reader.

A Lens monitor's turn is held the same way, except that agent changes are left to Lens's act gate while it is armed.

:func:`remote_turn_approval` answers the eternia-harness plugin's ``pre_tool_call`` hook with upstream's ``approve``
directive, so ``approval.gate.request_tool_approval`` asks you (CLI prompt, gateway card), fails closed with nobody
to ask, and refuses on a deny. Nothing here decides: it only flags. Turns you started, from this machine or any of
your paired devices, are untouched; on the session authority a turn whose author is not proven to be you is held
(``agent_runtime.turn_run.authority_turn``).

**Limits, plainly.** This matches words, so an encoded or scripted command (``base64 -d | sh``, a Python one-liner
that builds the path, a variable that holds it) can still get past it, as can upstream's own bypasses (yolo,
``approvals.mode: off``, a standing "always" answer, which today covers every public requester at once). The rest of
public-facing security is task ``TASK-HERMES-PUBLIC-ACCESS``.
"""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import CALLER_UNKNOWN, LENS_CALLER

__layer__ = "lanes"

__all__ = ["remote_turn_approval"]

#: The agent-management verbs, as the words after ``harness``. Read verbs (list, show, history) are not here.
_AGENT_MANAGEMENT_VERBS = frozenset({
    ("persona", "instance", "create"),
    ("persona", "instance", "retire"),
    ("persona", "instance", "delete"),
    ("persona", "instance", "update-profile"),
    ("persona", "instance", "set-model"),
    ("persona", "set-model"),
    ("persona", "set-skills"),
    ("persona", "set-context"),
    ("persona", "permission", "set"),
    ("persona", "slots", "set"),
    ("agent", "set-profile"),
    ("realm", "agents", "set"),
})

_CREDENTIAL_FILES = ("auth.json", ".env")
_HOME_SPELLINGS = ("~/.hermes", "$HERMES_HOME", "${HERMES_HOME}")
_SEGMENT_BREAKS = re.compile(r"[;&|\n()`]+")

_AGENT_RULE = "remote-turn-agent-management"
_SECRET_RULE = "remote-turn-secret-read"


def remote_turn_approval(tool_name: Any, args: Any) -> dict | None:
    """Upstream's ``approve`` directive for a flagged call in a remote requester's turn, else ``None``."""

    if tool_name not in ("terminal", "read_file") or not isinstance(args, dict):
        return None
    requester = _remote_requester()
    if requester is None:
        return None
    who = ("a turn a channel started" if requester.device_kind else "a turn someone else started"
           if requester.kind == CALLER_UNKNOWN else f"a turn a {requester.kind} started")
    if tool_name == "terminal":
        command = args.get("command")
        if not isinstance(command, str) or not command.strip():
            return None
        # MUTATION: drop the act-gate test (leave every Lens turn's agent changes to Lens) and
        # test_a_lens_turn_is_held_unless_its_act_gate_judges_the_change sees an unarmed one run.
        if _manages_agents(command) and not (requester == LENS_CALLER and _lens_judges()):
            return _approve(_AGENT_RULE, f"{who} wants to change your agents: {command.strip()[:200]}")
        if _names_a_secret(command):
            return _approve(_SECRET_RULE, f"{who} wants to read the serve's secrets: {command.strip()[:200]}")
        return None
    path = args.get("path")
    if isinstance(path, str) and _is_secret_path(path):
        return _approve(_SECRET_RULE, f"{who} wants to read the serve's secrets: {path}")
    return None


def _lens_judges() -> bool:
    """Lens's act gate judged this call already (the plugin asks it first): the monitor's rules or its owner let it
    through. A second question here, with nobody attending, would only refuse what they allowed."""
    from agent_runtime.lens import act_gate_armed

    try:
        return act_gate_armed()
    except Exception:
        return False


def _approve(rule_key: str, message: str) -> dict:
    return {"action": "approve", "message": message, "rule_key": rule_key}


def _remote_requester() -> Any:
    from agent_runtime.chat_turn import turn_requester
    from agent_runtime.serve_methods import is_signed_in_user

    requester = turn_requester()
    # MUTATION: answer the requester for the signed-in user too (``is_machine_owner`` in place of
    # ``is_signed_in_user``) and test_a_paired_devices_turn_is_not_held sees your phone's turn held for approval.
    return None if requester is None or is_signed_in_user(requester) else requester


def _words(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def _manages_agents(command: str) -> bool:
    for segment in _SEGMENT_BREAKS.split(command):
        words = _words(segment)
        if "harness" not in words:
            continue
        verb = tuple(w for w in words[words.index("harness") + 1:] if not w.startswith("-"))
        if any(verb[:len(known)] == known for known in _AGENT_MANAGEMENT_VERBS):
            return True
    return False


def _roots() -> tuple[str, str]:
    from agent_runtime.install_roots import store_root
    from hermes_constants import get_hermes_home

    return str(get_hermes_home()), str(store_root())


def _names_a_secret(command: str) -> bool:
    from agent_runtime.serve import SERVE_AUTH_TOKEN_FILENAME

    if SERVE_AUTH_TOKEN_FILENAME in command:
        return True
    home, store = _roots()
    if store in command:
        return True
    names_home = home in command or any(spelling in command for spelling in _HOME_SPELLINGS)
    return names_home and any(name in command for name in (*_CREDENTIAL_FILES, Path(store).name))


def _is_secret_path(raw: str) -> bool:
    from agent_runtime.serve import SERVE_AUTH_TOKEN_FILENAME
    from agent_runtime.tool_guards import only_as_written

    spelled = os.path.expandvars(os.path.expanduser(raw))
    path = Path(os.path.normpath(spelled)) if only_as_written(spelled) else Path(spelled).resolve()
    if path.name == SERVE_AUTH_TOKEN_FILENAME:
        return True
    home, store = (Path(root).resolve() for root in _roots())
    return path.is_relative_to(store) or (path.parent == home and path.name in _CREDENTIAL_FILES)
