"""``runtime.engines.in_use``: which folder each running process of this root imports its engines from.

Handing a process a folder proves nothing, so each one says it of itself: this serve here, the process the chats run in
over its control socket (``owner_whole.ENGINES``). Workers and helpers are not listed: they are short, and start with the
folders of the process that starts them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.providers import engines_here
from agent_runtime.serve.lifecycle.owner_change import answering_owner

__layer__ = "lanes"
__all__ = ["ENGINES_CONTRACT", "engines_in_use"]

ENGINES_CONTRACT = 1


def engines_in_use(home: Path) -> dict[str, Any]:
    """``{contract, processes: [{process, this_install, answered, restarts_when_idle, engines, problems, ran}]}``. The chats' process is
    left out when none runs. ``this_install`` is None when it cannot be told, ``engines`` when it did not say them (an
    older one, or one without Eternia's plugin). ``restarts_when_idle``: once nothing runs in it, it leaves by itself for
    one with the current folders. ``problems``: ``{pack: why}`` of the engines it was handed and does not use:
    ``damaged``, ``held`` (being changed) or ``unverified`` (no lock file, or no catalog of its build).
    ``ran``: ``{pack: folder}`` of those that finished real work in it since it started: a sound made, a take transcribed,
    a token given out, a reply received."""

    rows = [_row("serve", this_install=True, restarts=False, uses=engines_here())]
    chats = _chats(home)
    return {"contract": ENGINES_CONTRACT, "processes": rows if chats is None else [*rows, chats]}


def _row(process: str, *, this_install: bool | None, restarts: bool,
         uses: tuple[dict[str, str], dict[str, str], dict[str, str]] | None) -> dict[str, Any]:
    engines, problems, ran = uses or (None, None, None)
    return {"process": process, "this_install": this_install, "answered": engines is not None,
            "restarts_when_idle": restarts, "engines": engines, "problems": problems, "ran": ran}


def _chats(home: Path) -> dict[str, Any] | None:
    from agent_runtime.store import owner_in_this_process
    from hermes_cli.gateway_runtime import discover_gateway_endpoint
    from hermes_constants import get_default_hermes_root

    if owner_in_this_process() is not None:  # a phone: the serve's own row
        return None
    if (owner := answering_owner(get_default_hermes_root(home=home))) is None:
        silent = discover_gateway_endpoint(home).state != "absent"
        return _row("chats", this_install=None, restarts=False, uses=None) if silent else None
    return _row("chats", this_install=owner.ours, uses=owner.uses,
                restarts=owner.on_demand and owner.ours is True and owner.engines is not None)
