"""The fork feature map's copy of Eternia's calls export: which Eternia entries make each RPC call.

Split out of ``scripts/fork_feature_map.py`` so the map stays under its W0-G1 size ceiling (row
``RT-PKG-EACH-FORK-FEATURE-SHOWS-WHICH-ETERNIA-CAPABILITIES-USE-ITS-CALLS``). The copy is
``eternia-callers.json`` beside the map's source, taken from Eternia's capability map
(``EterniaLauncher/docs/architecture/capability_map/hermes_calls.json``); the map loads it with
:func:`load_callers` and ``--check --eternia`` compares it with :func:`stale_callers`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

CALLERS = "docs/agent-runtime-harness/reference/eternia-callers.json"
#: Where Eternia's capability map writes the export, inside an Eternia checkout.
ETERNIA_EXPORT = "docs/architecture/capability_map/hermes_calls.json"
METHOD = re.compile(r"^(?:runtime|peer)(?:\.[a-z0-9_]+)+(?:\.\*)?$")
#: A fork command as both maps name it: its words after ``hermes`` (``harness realm sync pull``).
COMMAND = re.compile(r"^[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*)*$")


@dataclass
class Callers:
    """Eternia's calls export: each method (or built-at-run-time head, ``x.*``) → the Eternia entries
    (capabilities, features, ``parked/<area>``) whose files make it."""

    calls: dict[str, list[str]]
    prefixes: dict[str, list[str]]
    commands: dict[str, list[str]] = field(default_factory=dict)  # fork command -> the entries that run it

    def of_command(self, command: str) -> list[str]:
        """The entries that run ``command``."""
        return sorted(self.commands.get(command, ()))

    def of(self, method: str) -> list[str]:
        """The entries that make ``method``: by name, or through a head it falls under. A name Eternia
        holds as a head without the ``.*`` (``runtime.map``, built on as ``runtime.map.set``) counts as one."""
        out = set(self.calls.get(method, ()))
        for name, ids in self.calls.items():
            if method.startswith(name + "."):
                out.update(ids)
        for head, ids in self.prefixes.items():
            if method.startswith(head[:-1]):
                out.update(ids)
        return sorted(out)


def load_callers(text: str) -> tuple[Callers | None, list[str]]:
    """The export's calls and every problem with its shape (a malformed copy draws no callers)."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, [f"{CALLERS}: not JSON ({exc})"]
    problems: list[str] = []
    out: dict[str, dict[str, list[str]]] = {}
    for key, pattern in (("calls", False), ("prefixes", True)):
        block = data.get(key) if isinstance(data, dict) else None
        if not isinstance(block, dict):
            problems.append(f"{CALLERS}: {key} is not a map of method to entry ids")
            continue
        for method, ids in block.items():
            if not METHOD.match(method) or method.endswith(".*") != pattern:
                problems.append(f"{CALLERS}: {key} names {method!r}, not a runtime.* / peer.* "
                                f"{'head ending .*' if pattern else 'method'}")
            # MUTATION: accept an empty id list and test_fork_feature_map's "a malformed eternia callers copy is a
            # problem" reddens.
            if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
                problems.append(f"{CALLERS}: {method!r} lists no Eternia entry ids")
        out[key] = block
    commands = data.get("commands", {}) if isinstance(data, dict) else {}
    if not isinstance(commands, dict):
        problems.append(f"{CALLERS}: commands is not a map of command to entry ids")
        commands = {}
    for command, ids in commands.items():
        if not COMMAND.match(command):
            problems.append(f"{CALLERS}: commands names {command!r}, not a command's words after hermes")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
            problems.append(f"{CALLERS}: {command!r} lists no Eternia entry ids")
    if problems:
        return None, problems
    return Callers(out["calls"], out["prefixes"], commands), []


def stale_callers(copy: str, source: str) -> list[str]:
    """The problem when the committed copy differs from the export in an Eternia checkout."""
    # MUTATION: return [] here and test_fork_feature_map's "check flags a stale eternia callers copy" reddens.
    if json.loads(copy) == json.loads(source):
        return []
    return [f"{CALLERS}: stale against the Eternia checkout's {ETERNIA_EXPORT}; "
            "run --refresh <Eternia checkout>"]
