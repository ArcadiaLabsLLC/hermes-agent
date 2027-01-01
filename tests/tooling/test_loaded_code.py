"""The gate on what each Hermes program loads in a bare start (``scripts/loaded_code.py``).

A package in ``AT_REST`` may not be there; the failure names it and the lines that brought it in. Move that import to
where the package is first used. ``ROOM`` catches a big jump only, so it lies about a tenth above what was measured;
an update from upstream may need more: raise the number and say why in its line. Modules, never MB: MB differ per
computer, and one module can hold a hundred of them, which the profiler is for.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("loaded_code", Path(__file__).resolve().parents[2] / "scripts" / "loaded_code.py")
starts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(starts)

AT_REST = {
    "serve": {
        "tools.schemas": "every tool's code; a serve runs no turn and knows tools by name",
        "run_agent": "the chat engine", "openai": "a model client", "anthropic": "a model client",
        "mcp": "tool servers are a chat's", "fastapi": "upstream's web dashboard", "httpx": "it asks no model at rest",
        "snowballstemmer": "the tool search of a chat", "gateway.platforms._shared": "messaging, and the turn code behind it",
        "terminal_backends.process_registry": "it starts no program for an agent",
        "approval.gate": "nobody is asked here",
    },
    "chat": {
        "mcp": "when a server or a sign-in needs it", "anthropic": "when an agent uses it",
        "openai": "1,300 modules, loaded beside the start and never in it", "aiohttp": "scheduled jobs over HTTP",
    },
}
#: Measured 2026-12-31: serve 1,644, chat 2,388.
ROOM = {"serve": 1800, "chat": 2630}


@pytest.mark.parametrize("program", sorted(AT_REST))
def test_a_bare_start_holds_only_what_it_needs(program, tmp_path):
    """About 4 s a start, the serve's two: a fresh process's imports are what it checks. MUTATION: import ``httpx`` at the top of
    ``agent_runtime/chat_turn/record/summary_call_usage.py`` and the serve's case names it with its chain."""
    account = starts.account(program, tuple(AT_REST[program]), tmp_path / "home")
    held = [f"{name} ({AT_REST[program][name]}), brought by " + " -> ".join(chain or ["an import our tree did not make"])
            for name, chain in account["brought"].items()]
    assert not held, "loaded in a bare start:\n" + "\n".join(held)
    assert account.get("tools", 1) > 0, "control: the serve described an agent with tools"
    largest = ", ".join(f"{row['name']} {row['modules']}" for row in sorted(account["packages"], key=lambda r: -r["modules"])[:8])
    assert account["modules"] <= ROOM[program], f"{account['modules']} modules, room for {ROOM[program]}. Most: {largest}"
