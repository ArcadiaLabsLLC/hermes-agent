"""The CLI's mint of the serve's authority: a ``harness`` verb that runs a guarded feature asks ``authorize`` once
for ``CLI_CONSOLE`` at its own entry and hands the feature what it mints (plan
``docs/agent-runtime-harness/planned/call-authorization-option-a.md``; Ruling A's CLI mirror).

``CLI_CONSOLE`` is a constant nothing on argv steers; the argv lane refuses every gateway connection before a verb
runs, so no remote frame reaches this mint.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"

__all__ = ["cli_authority"]


def cli_authority(method: str) -> Any:
    """The decision for the operator's shell on *method* (at its registered tier); its ``authority`` on an allow."""

    from agent_runtime.serve import authorize, method_tier
    from agent_runtime.vocabulary import CLI_CONSOLE

    return authorize(method_tier(method), CLI_CONSOLE, method=method)
