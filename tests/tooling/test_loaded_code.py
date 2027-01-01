"""The gate on what each Hermes program loads in a bare start (``scripts/loaded_code.py``).

A package in ``AT_REST`` may not be there; the failure names it and the lines that brought it in. Move that import to
where the package is first used. ``ROOM`` catches a big jump only, so it lies a little above what was measured (the chat's: less
than the 117 modules upstream's newest release would add);
an update from upstream may need more: raise the number and say why in its line. Modules, never MB: MB differ per
computer, and one module can hold a hundred of them, which the profiler is for.

``STANDS`` is the gate on what never ends there. A new thread fails until its line says why it cannot wait for what it
looks for, or end: whoever changes a thing can say so, and what is due at a time can stand on disk until then. The
chat process' list is in ``tests/agent_runtime/test_owner_loops.py``, which has a real one running.
"""

from __future__ import annotations

import importlib.util
import re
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
#: Measured 2026-12-31: serve 1,812 (1,644 without its socket and discussions), chat 2,388.
ROOM = {"serve": 2000, "chat": 2450}
STANDS = {
    "MainThread": "waits to be told to stop",
    "gateway-publication": "waits for the listener's news",
    "harness-serve-lens-forge": "each second while there is a monitor, for an owed episode; else asleep",
    "harness-serve-lens-ingress-stop": "waits for the end, to close a door",
    "harness-serve-lens-poller": "each second while there is a monitor, for a feed that is due; else asleep",
    "harness-serve-liveness": "tells every 5 s that something runs; else asleep until something begins",
    "harness-serve-owed": "each second while an answer is owed between agents; else asleep",
    "harness-serve-parent-watch": "waits for the system to say that Eternia ended",
    "harness-serve-owner-news": "one standing question to the chats' process: what moved?",
    "harness-serve-owner-question": "Windows: carries that question, and ends with its answer",
    "harness-serve-read": "answers requests", "harness-serve": "answers requests",
    "harness-serve-scheduler": "fires schedules, one look a minute",
    "harness-serve-socket-accept": "Eternia's line",
    "harness-workspace-chat-fold": "what another computer pushed tells nobody; one look in five minutes",
}


@pytest.mark.parametrize("program", sorted(AT_REST))
def test_a_bare_start_holds_only_what_it_needs(program, tmp_path):
    """About 4 s a start, the serve's two: a fresh process's imports are what it checks. MUTATION: import ``httpx`` at the top of
    ``agent_runtime/chat_turn/record/summary_call_usage.py`` and the serve's case names it with its chain."""
    account = starts.account(program, tuple(AT_REST[program]), tmp_path / "home")
    held = [f"{name} ({AT_REST[program][name]}), brought by " + " -> ".join(chain or ["an import our tree did not make"])
            for name, chain in account["brought"].items()]
    assert not held, "loaded in a bare start:\n" + "\n".join(held)
    # MUTATION: start one more thread in ``BackgroundWorkers._start_background_workers`` and it is named here.
    unexplained = {re.sub(r"_\d+$", "", name) for name in account.get("standing", ())} - set(STANDS)
    assert not unexplained, f"say in STANDS why each of these cannot wait or end: {sorted(unexplained)}"
    assert account.get("tools", 1) > 0, "control: the serve described an agent with tools"
    largest = ", ".join(f"{row['name']} {row['modules']}" for row in sorted(account["packages"], key=lambda r: -r["modules"])[:8])
    assert account["modules"] <= ROOM[program], f"{account['modules']} modules, room for {ROOM[program]}. Most: {largest}"
