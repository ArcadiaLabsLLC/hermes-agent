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

from agent_runtime.observability import LIFE, record_work, recording_now, what_is_kept, what_is_loaded, what_it_did_at_the_start
from agent_runtime.serve.lifecycle.owner_news import NEWS_VERB, answer_when_something_rings, let_the_askers_go

__layer__ = "lanes"
__all__ = ["JOBS_VERB", "LOADED_CONTRACT", "LOADED_VERB", "RECORD_WORDS", "jobs_record", "join_the_recording", "loaded_code",
           "say_what_is_loaded"]

LOADED_CONTRACT = 1
LOADED_VERB = "eternia-loaded-code"
JOBS_CONTRACT = 1
JOBS_VERB = "eternia-jobs-record"
RECORD_WORDS = ("start", "clock", "stop")


def loaded_code(home: Path) -> dict[str, Any]:
    """``{contract, processes: [{process: serve | chats, modules, bytes, owners, packages, kept}]}``
    (``observability.what_is_loaded``, ``what_is_kept``). The chats' process is left out where none runs, where it does not answer, and
    where the chats run in this one."""
    chats = _ask_the_chats(home, LOADED_VERB, timeout=45.0)  # it weighs what it holds, and lets chats go first
    rows = [{"process": "serve", **_loaded()}, *([{"process": "chats", **chats}] if chats else [])]
    return {"contract": LOADED_CONTRACT, "processes": rows}


def _loaded() -> dict[str, Any]:
    return {**what_is_loaded(), "kept": what_is_kept()}


def jobs_record(home: Path, word: str, identity: str | None = None) -> dict[str, Any]:
    """``{contract, programs: [{program: serve | chats, life, now_ns, since_ns, ...}]}`` for one of :data:`RECORD_WORDS`
    (``observability.work_record``), at the stop each with its own ``start`` (``observability.start_record``). One program
    where the chats run in this one. One that joined and no longer answers is there as ``{program, life, gone: true}``."""
    joined = now[1] if word == "stop" and (now := recording_now()) is not None and now[0] == identity else {}
    chats = _ask_the_chats(home, JOBS_VERB, {"record": word, "recording": identity})
    programs = [{"program": "serve", **_said(word, identity)}, *([{"program": "chats", **chats}] if chats else [])]
    _remember(identity, chats)
    answered = {each.get("life") for each in programs}
    # MUTATION: leave them out and test_a_chat_process_that_ended_is_said_to_be_gone hears of one that looks idle.
    gone = [{"program": program, "life": life, "gone": True} for life, program in joined.items() if life not in answered]
    return {"contract": JOBS_CONTRACT, "programs": [*programs, *gone]}


def join_the_recording(home: Path) -> None:
    """The chats' process can be asked now: where this serve records, it does too, from here on."""
    if (now := recording_now()) is not None:
        _remember(now[0], _ask_the_chats(home, JOBS_VERB, {"record": "start", "recording": now[0]}))


def _remember(identity: str | None, chats: dict[str, Any] | None) -> None:
    now = recording_now()
    if chats and now is not None and now[0] == identity and isinstance(life := chats.get("life"), str):
        now[1][life] = "chats"


def _said(word: str, identity: str | None) -> dict[str, Any]:
    from agent_runtime.serve.registry.boot_timeline import BootTimeline

    # At the stop alone: what it did then is over by then, and whoever came late is asked too.
    start = {"start": what_it_did_at_the_start(BootTimeline().process_start_monotonic)} if word == "stop" else {}
    return {"life": LIFE, **record_work(word, identity), **start}


def _ask_the_chats(home: Path, verb: str, params: dict[str, Any] | None = None, *, timeout: float = 5.0) -> dict[str, Any] | None:
    from agent_runtime.store import owner_in_this_process
    from gateway.control_socket import query_gateway_control
    from hermes_constants import get_default_hermes_root

    if owner_in_this_process() is not None:
        return None
    return query_gateway_control(get_default_hermes_root(home=home), verb, params=params, timeout=timeout)


def _record(params: dict[str, Any]) -> dict[str, Any]:
    word = params.get("record")
    return _said(word, params.get("recording")) if word in RECORD_WORDS else {}


def say_what_is_loaded() -> None:
    """The gateway's control socket answers :data:`LOADED_VERB`, :data:`JOBS_VERB` and ``owner_news.NEWS_VERB``. Called before it opens, once a process or oftener."""
    from gateway.control_socket import GatewayControlServer

    made = GatewayControlServer.__init__
    if hasattr(made, "__wrapped__"):
        return

    @functools.wraps(made)
    def with_the_verbs(self: Any, home: Path | None = None, *, verb_handlers: Any = None) -> None:
        made(self, home, verb_handlers={
            **(verb_handlers or {}), LOADED_VERB: _loaded, JOBS_VERB: _record,
            NEWS_VERB: answer_when_something_rings})

    GatewayControlServer.__init__ = with_the_verbs
    let_the_askers_go(GatewayControlServer)
