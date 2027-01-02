"""What this program tells Eternia's profiler of itself: what it has loaded (``runtime.loaded_code``) and what it works on
while it records (``runtime.jobs.record``).

Names of packages and of jobs, sizes and times, nothing else. It answers its own machine's Eternia alone
(``LOCAL_CONSOLE_METHODS``). No tool of an agent asks either.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.observability import LIFE, record_work, what_is_kept, what_is_loaded, what_it_did_at_the_start, what_it_waited_for, what_loading_cost

__layer__ = "lanes"
__all__ = ["JOBS_CONTRACT", "LOADED_CONTRACT", "RECORD_WORDS", "jobs_record", "loaded_code"]

LOADED_CONTRACT = 1
JOBS_CONTRACT = 1
RECORD_WORDS = ("start", "clock", "stop")


def loaded_code() -> dict[str, Any]:
    """``{contract, processes: [{process: serve, modules, bytes, owners, packages, kept}]}``
    (``observability.what_is_loaded``, ``what_is_kept``)."""
    return {"contract": LOADED_CONTRACT, "processes": [{"process": "serve", **what_is_loaded(), "kept": what_is_kept()}]}


def jobs_record(word: str, identity: str | None = None) -> dict[str, Any]:
    """``{contract, programs: [{program: serve, life, now_ns, since_ns, ...}]}`` for one of :data:`RECORD_WORDS`
    (``observability.work_record``), at the stop with how it started, its chats among it (``observability.start_record``), and
    what its loads cost (``fork_install.load_watch``) and what it waited for (``wait_watch``) where Eternia asked for that
    before it started, else null."""
    from agent_runtime.serve.registry.boot_timeline import BootTimeline

    start = {"start": what_it_did_at_the_start(BootTimeline().process_start_monotonic),
             "loads": what_loading_cost(), "waits": what_it_waited_for()} if word == "stop" else {}
    return {"contract": JOBS_CONTRACT, "programs": [
        {"program": "serve", "life": LIFE, **record_work(word, identity), **start}]}
