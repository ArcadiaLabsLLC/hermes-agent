"""The harness query package: one read-only core for roster / instance / sessions / live QA.

Owner rows: hermes ``runtime-queue.md`` HQ1 (the core, the tool, the verb) and
HQ2 (the skill that routes agents to it). Evidence: launcher
``docs/mission_control/SIX_SCREENSHOT_FINDINGS_2026-10-01.md`` F1-F5 — a lookup
turn spent 126 s on three 907 KB snapshots and then claimed a QA session no
receipt named.

Modules (lowest first):

- ``core``: answers the four read-only questions (roster, one instance, its sessions, live QA) from the first-class
  readers, as small typed answers.

Doors onto it: the in-turn tool ``harness_query`` (``tools/harness_query_tool.py``,
in-process, so it is the serve answering whenever the turn runs in the serve)
and the verb ``hermes harness query`` (``hermes_cli/harness_parts/query_commands.py``: the running serve
first, which alone observes hot/busy/cold, a direct read of this core otherwise).
Stores written: none.
"""

from __future__ import annotations

from agent_runtime.agents.identity.harness_query.core import LIVE_RUNTIME_STATES, QA_PERSONA_ID, QUESTIONS, answer, observer, resolve_instance

__layer__ = "lanes"

__all__ = [
    "LIVE_RUNTIME_STATES",
    "QA_PERSONA_ID",
    "QUESTIONS",
    "answer",
    "observer",
    "resolve_instance",
]
