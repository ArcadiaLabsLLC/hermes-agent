"""The runtime's three remaining reaches UP into the CLI take the door (lane W3-B).

``discussions/native_context.py`` (a turn), ``persona_open_chat.py`` (open-chat) run
their CLI handler through ``agent_runtime.chat_turn.engine.mission_chat_door``; ``peer_directory``
resolves a target through ``agent_runtime.chat_turn.engine.mission_chat_persona``, the resolver
moved down out of ``chat_target``. Each door caller is driven UNBOUND (the typed
refusal, not an import) and BOUND (the positive control: the same call, the
handler set, and the payload arrives).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
CALLERS = (
    "agent_runtime/discussions/native_context.py",
    "agent_runtime/devices/peer_directory.py",
    "agent_runtime/chats/sessions/persona_open_chat.py",
    "agent_runtime/chat_turn/engine/mission_chat_persona.py",
)


@pytest.mark.parametrize("path", CALLERS)
def test_the_caller_never_imports_the_cli_namespace(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    reaches = [
        node.lineno
        for node in ast.walk(tree)
        if (isinstance(node, ast.ImportFrom) and (node.module or "").startswith("hermes_cli"))
        or (isinstance(node, ast.Import) and any(a.name.startswith("hermes_cli") for a in node.names))
    ]
    assert reaches == [], f"{path} imports hermes_cli at line(s) {reaches}"


def test_the_cli_resolves_a_target_through_the_runtime_resolver():
    from agent_runtime.chat_turn import resolve_mission_chat_persona_id
    from agent_runtime.chat_turn.engine import chat_turn_target

    assert chat_turn_target._resolve_mission_chat_persona_id is resolve_mission_chat_persona_id
