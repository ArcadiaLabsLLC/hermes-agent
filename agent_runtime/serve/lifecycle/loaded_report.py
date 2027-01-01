"""What this serve and the process the chats run in tell Eternia's profiler, each of itself: what they have loaded
(``runtime.loaded_code``) and what they work on while it records (``runtime.jobs.record``).

Names of packages and of jobs, sizes and times, nothing else. The serve answers its own machine's Eternia alone
(``LOCAL_CONSOLE_METHODS``); the other process answers on its control socket, which takes programs of this computer's
user and never a ticket, a paired device or a messaging user. No tool of an agent asks either.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

from agent_runtime.observability import record_work, what_is_loaded
from agent_runtime.serve.lifecycle.owner_news import NEWS_VERB, answer_when_something_rings, let_the_askers_go

__layer__ = "lanes"
__all__ = ["JOBS_VERB", "LOADED_CONTRACT", "LOADED_VERB", "RECORD_WORDS", "jobs_record", "loaded_code", "say_what_is_loaded"]

LOADED_CONTRACT = 1
LOADED_VERB = "eternia-loaded-code"
JOBS_CONTRACT = 1
JOBS_VERB = "eternia-jobs-record"
RECORD_WORDS = ("start", "clock", "stop")


def loaded_code(home: Path) -> dict[str, Any]:
    """``{contract, processes: [{process: serve | chats, modules, bytes, owners, packages}]}``
    (``observability.what_is_loaded``). The chats' process is left out where none runs, where it does not answer, and
    where the chats run in this one."""
    chats = _ask_the_chats(home, LOADED_VERB)
    rows = [{"process": "serve", **what_is_loaded()}, *([{"process": "chats", **chats}] if chats else [])]
    return {"contract": LOADED_CONTRACT, "processes": rows}


def jobs_record(home: Path, word: str) -> dict[str, Any]:
    """``{contract, programs: [{program: serve | chats, now_ns, ...}]}`` for one of :data:`RECORD_WORDS`
    (``observability.work_record``). One program where the chats run in this one."""
    chats = _ask_the_chats(home, JOBS_VERB, {"record": word})
    return {"contract": JOBS_CONTRACT, "programs": [
        {"program": "serve", **record_work(word)}, *([{"program": "chats", **chats}] if chats else [])]}


def _ask_the_chats(home: Path, verb: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    from agent_runtime.store import owner_in_this_process
    from gateway.control_socket import query_gateway_control
    from hermes_constants import get_default_hermes_root

    if owner_in_this_process() is not None:
        return None
    return query_gateway_control(get_default_hermes_root(home=home), verb, params=params, timeout=5.0)


def _record(params: dict[str, Any]) -> dict[str, Any]:
    word = params.get("record")
    return record_work(word) if word in RECORD_WORDS else {}


def say_what_is_loaded() -> None:
    """The gateway's control socket answers :data:`LOADED_VERB`, :data:`JOBS_VERB` and ``owner_news.NEWS_VERB``. Called before it opens, once a process or oftener."""
    from gateway.control_socket import GatewayControlServer

    made = GatewayControlServer.__init__
    if hasattr(made, "__wrapped__"):
        return

    @functools.wraps(made)
    def with_the_verbs(self: Any, home: Path | None = None, *, verb_handlers: Any = None) -> None:
        made(self, home, verb_handlers={
            **(verb_handlers or {}), LOADED_VERB: what_is_loaded, JOBS_VERB: _record,
            NEWS_VERB: answer_when_something_rings})

    GatewayControlServer.__init__ = with_the_verbs
    let_the_askers_go(GatewayControlServer)
