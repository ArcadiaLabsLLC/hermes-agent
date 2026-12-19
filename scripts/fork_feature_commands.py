"""The fork feature map's commands and its links export: which feature owns each fork CLI command, and
the registry Eternia's capability map copies.

Split out of ``scripts/fork_feature_map.py`` (row
``RT-PKG-EACH-FORK-FEATURE-OWNS-ITS-CALLS-AND-COMMANDS-AND-EVERY-ONE-HAS-AN-OWNER``; owner 2026-12-19, asked
"shouldn't it be package, and then modules in the python package, feature notes its module and package in
capability map and links its rpcs and commands?" and said "yes"). The fork's commands are every verb of the
``hermes harness`` parser tree (``scripts/emit_harness_command_directory.py`` walks the same tree), the
``hermes namespace`` verbs (dispatched before argparse) and ``hermes postinstall``; each is named by its
words after ``hermes`` (``harness realm sync pull``). A feature's ``commands:`` claims them: an exact name,
or ``<words> *`` for every command under those words; the longest pattern wins.

``hermes-links.json`` beside the map's source is the registry Eternia copies (its capability map's
``--refresh-hermes``): each feature's package, module and door, and the calls and commands it owns.
"""

from __future__ import annotations

import argparse
import json
from typing import Iterable, Protocol

LINKS = "docs/agent-runtime-harness/reference/hermes-links.json"


class Owning(Protocol):
    id: str
    feature: str
    commands: list[str]


def _verbs(parser: argparse.ArgumentParser, path: tuple[str, ...]) -> Iterable[str]:
    """Every runnable verb under ``parser``: one with a handler, or one with no verbs under it."""
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if parser._defaults.get("func") is not None or not subs:
        yield " ".join(path)
    for action in subs:
        seen: set[int] = set()
        for name, child in action.choices.items():
            if id(child) not in seen:  # an alias shares its canonical verb's parser
                seen.add(id(child))
                yield from _verbs(child, (*path, name))


def registered_commands() -> list[str]:
    """The fork's commands, read from the parser declarations (no handler runs)."""
    from hermes_cli.harness_parts.parser import build_parser
    from hermes_cli.namespace_cmd import _namespace_parser

    root = argparse.ArgumentParser(prog="hermes")
    build_parser(root.add_subparsers(dest="command", required=True))
    harness = next(a for a in root._actions if isinstance(a, argparse._SubParsersAction)).choices["harness"]
    out = set(_verbs(harness, ("harness",)))
    out.update(set(_verbs(_namespace_parser(), ("namespace",))) - {"namespace"})
    out.add("postinstall")
    return sorted(out)


def _hit(pattern: str, command: str) -> bool:
    return command == pattern or (pattern.endswith(" *") and command.startswith(pattern[:-1]))


def claim_commands(commands: Iterable[str], owners: list[Owning]) -> tuple[dict[str, Owning], list[str]]:
    """Each command's owner (the longest pattern wins) and the problems: a command two owners claim at one
    rank, a command no owner claims, a pattern naming no command."""
    commands = list(commands)
    claimed: dict[str, Owning] = {}
    problems: list[str] = []
    for command in commands:
        best: list[tuple[int, Owning]] = []
        for owner in owners:
            for pattern in owner.commands:
                if not _hit(pattern, command):
                    continue
                rank = len(pattern) + (1 if command == pattern else 0)
                if not best or rank > best[0][0]:
                    best = [(rank, owner)]
                elif rank == best[0][0] and owner.id != best[0][1].id:
                    best.append((rank, owner))
        if len(best) > 1:
            problems.append(f"command {command!r}: claimed twice, by {' and '.join(o.id for _, o in best)}")
        if best:
            claimed[command] = best[0][1]
        else:
            # MUTATION: drop this append and test_fork_feature_map's "an unowned call or command is a problem"
            # reddens.
            problems.append(f"command {command!r}: no feature's commands: claims it")
    for owner in owners:
        for pattern in owner.commands:
            if not any(_hit(pattern, c) for c in commands):
                problems.append(f"{owner.id}: command pattern {pattern!r} matches no fork command")
    return claimed, problems


def package_and_module(home: str) -> tuple[str, str]:
    """A feature's Python package (its home's top folder) and module (its home, dotted)."""
    dotted = home.strip("/").replace("/", ".")
    return dotted.split(".")[0], dotted


def links(features: list, calls: dict[str, Owning], commands: dict[str, Owning],
          pushes: dict[str, set[str]] | None = None) -> str:
    """The registry Eternia copies: per feature, its package, module, door, calls, commands and pushes (the
    ``runtime.*`` / ``peer.*`` names its files hold that are no registered call: the events it pushes)."""
    out = {}
    for f in features:
        package, module = package_and_module(f.home)
        out[f.id] = {"package": package, "module": module, "door": f.door,
                     "calls": sorted(m for m, o in calls.items() if o.feature == f.id),
                     "commands": sorted(c for c, o in commands.items() if o.feature == f.id),
                     "pushes": sorted((pushes or {}).get(f.id, ()))}
    return json.dumps({
        "generatedBy": "python scripts/fork_feature_map.py --write",
        "about": "Each fork feature's Python package, module (its home, dotted) and door, and the serve-RPC "
                 "calls and CLI commands it owns, and the names it pushes (events: names in its files that are no "
                 "registered call). Eternia's capability map copies this file "
                 "(dart tool/monorepo/capability_map.dart --refresh-hermes <hermes checkout>).",
        "features": out,
    }, indent=1, sort_keys=False) + "\n"
