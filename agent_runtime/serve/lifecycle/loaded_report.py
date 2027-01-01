"""``runtime.loaded_code``: what this serve and the process the chats run in have loaded, each said by itself.

Names of packages and sizes, nothing else. The serve answers its own machine's Eternia alone
(``LOCAL_CONSOLE_METHODS``); the other process answers on its control socket, which takes programs of this computer's
user and never a ticket, a paired device or a messaging user. No tool of an agent asks either.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

from agent_runtime.observability import what_is_loaded

__layer__ = "lanes"
__all__ = ["LOADED_CONTRACT", "LOADED_VERB", "loaded_code", "say_what_is_loaded"]

LOADED_CONTRACT = 1
LOADED_VERB = "eternia-loaded-code"


def loaded_code(home: Path) -> dict[str, Any]:
    """``{contract, processes: [{process: serve | chats, modules, bytes, owners, packages}]}``
    (``observability.what_is_loaded``). The chats' process is left out where none runs, where it does not answer, and
    where the chats run in this one."""
    from agent_runtime.store import owner_in_this_process
    from gateway.control_socket import query_gateway_control
    from hermes_constants import get_default_hermes_root

    rows = [{"process": "serve", **what_is_loaded()}]
    if owner_in_this_process() is None:
        chats = query_gateway_control(get_default_hermes_root(home=home), LOADED_VERB, timeout=5.0)
        rows += [{"process": "chats", **chats}] if chats else []
    return {"contract": LOADED_CONTRACT, "processes": rows}


def say_what_is_loaded() -> None:
    """The gateway's control socket answers :data:`LOADED_VERB`. Called before it opens, once a process or oftener."""
    from gateway.control_socket import GatewayControlServer

    made = GatewayControlServer.__init__
    if hasattr(made, "__wrapped__"):
        return

    @functools.wraps(made)
    def with_the_verb(self: Any, home: Path | None = None, *, verb_handlers: Any = None) -> None:
        made(self, home, verb_handlers={**(verb_handlers or {}), LOADED_VERB: what_is_loaded})

    GatewayControlServer.__init__ = with_the_verb
