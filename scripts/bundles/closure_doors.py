"""What a file asks of a feature's door it holds as an object, for the bundle closure walk.

``from agent_runtime import chat_undo`` reads as an import of the door alone; the modules behind it are loaded by
``chat_undo.name``, or by whoever is handed the door and a name (``rpc_methods.first_call``). Without these rows a
bundle ships the door and not the feature.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator

_DOOR = re.compile(r"agent_runtime\.\w+")


def asked_of_doors(tree: ast.AST, dead: set[int]) -> Iterator[tuple[str, ast.AST]]:
    """``(door.name, where)`` for each. Of a door that is handed on, every word of the file that may be a name of it:
    the walk keeps those the door publishes."""
    doors: dict[str, str] = {}
    for node in ast.walk(tree):
        if id(node) in dead:
            continue
        if isinstance(node, ast.ImportFrom) and node.module == "agent_runtime" and not node.level:
            doors.update((alias.asname or alias.name, f"agent_runtime.{alias.name}") for alias in node.names)
        elif isinstance(node, ast.Import):
            doors.update((alias.asname or alias.name, alias.name) for alias in node.names if _DOOR.fullmatch(alias.name))
    if not doors:
        return
    read, words = set(), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            door = doors.get(_dotted(node.value))
            if door:
                read.add(id(node.value))
                if id(node) not in dead:
                    yield f"{door}.{node.attr}", node
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier():
            words.append(node)
    handed_on = {doors[node.id] for node in ast.walk(tree)
                 if isinstance(node, ast.Name) and node.id in doors and id(node) not in read | dead}
    # MUTATION: leave the words out and test_undo_and_a_chats_controls_are_in_the_bundle reddens.
    for door in sorted(handed_on):
        yield from ((f"{door}.{word.value}", word) for word in words if id(word) not in dead)


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""
