"""Send-path display-name guard for the mission-chat chokepoint.

DEFECT B (2026-07-18): ``_cmd_mission_chat_message`` passed the persona DEFAULT
display_name as ``open_chat(display_name=...)``, which applied unconditionally
and RENAMED an existing instance — the placement sibling ``personainst_qa_agent_2``
read "QA Agent" instead of "QA Agent (2)". The "(2)" is load-bearing (the
launcher conversational fold keys on persona+displayName), so the clobber folded
a sibling onto the primary's console channel.

The fix: the bind (``chats.sessions.chat_bind.bind_chat``) has one ``display_name``, and it
names a seat only when that bind makes it (a held seat keeps its name; a rename is a
reviewed edit). This AST guard pins that the send path hands its name through that one
parameter.
"""

import ast
from pathlib import Path
from tests._downstream.persona_source import package_source, turn_body


def _persona_commands_source() -> str:
    # The persona package's source as one text (tests/_downstream/persona_source.py).
    return package_source()


def _func(name: str) -> ast.FunctionDef:
    tree = ast.parse(_persona_commands_source())
    node = turn_body(tree, name)
    if node is not None:
        return node
    raise AssertionError(f"{name} not found in the persona package")


def _bind_chat_calls(func: ast.FunctionDef) -> list[ast.Call]:
    calls = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
        if name == "bind_chat":
            calls.append(node)
    return calls


def test_send_path_bind_chat_passes_default_display_name_not_authoritative():
    # ``bind_chat`` is a durable write, so it moved into the sole writer when
    # the turn body was split (2026-07-31).
    calls = _bind_chat_calls(_func("_mission_chat_commit_turn"))
    assert calls, "the mission-chat send path no longer binds a chat session via bind_chat"
    for call in calls:
        keywords = {kw.arg for kw in call.keywords}
        assert "display_name" in keywords, (
            "the send path must hand the persona default to bind_chat's display_name, "
            "which names only a seat this bind makes and never renames a held one"
        )