"""``runtime.engines.in_use``: which folder this program imports its engines from.

Handing a process a folder proves nothing, so it says it of itself. Workers and helpers are not listed: they are short,
and start with the folders of the process that starts them.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.providers import engines_here

__layer__ = "lanes"
__all__ = ["ENGINES_CONTRACT", "engines_in_use"]

ENGINES_CONTRACT = 1


def engines_in_use() -> dict[str, Any]:
    """``{contract, processes: [{process, this_install, answered, restarts_when_idle, engines, problems, ran}]}``, one row.
    ``problems``: ``{pack: why}`` of the engines it was handed and does not use:
    ``damaged``, ``held`` (being changed) or ``unverified`` (no lock file, or no catalog of its build).
    ``ran``: ``{pack: folder}`` of those that finished real work in it since it started: a sound made, a take transcribed,
    a token given out, a reply received."""

    engines, problems, ran = engines_here()
    return {"contract": ENGINES_CONTRACT, "processes": [
        {"process": "serve", "this_install": True, "answered": True, "restarts_when_idle": False,
         "engines": engines, "problems": problems, "ran": ran}]}
