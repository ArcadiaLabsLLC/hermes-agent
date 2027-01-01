"""What this program tells Eternia's profiler of itself: what it has loaded (``runtime.loaded_code``) and what it works on
while it records (``runtime.jobs.record``).

Names of packages and of jobs, sizes and times, nothing else. It answers its own machine's Eternia alone
(``LOCAL_CONSOLE_METHODS``). No tool of an agent asks either.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.observability import record_work, what_is_loaded

__layer__ = "lanes"
__all__ = ["JOBS_CONTRACT", "LOADED_CONTRACT", "RECORD_WORDS", "jobs_record", "loaded_code"]

LOADED_CONTRACT = 1
JOBS_CONTRACT = 1
RECORD_WORDS = ("start", "clock", "stop")


def loaded_code() -> dict[str, Any]:
    """``{contract, processes: [{process: serve, modules, bytes, owners, packages}]}`` (``observability.what_is_loaded``)."""
    return {"contract": LOADED_CONTRACT, "processes": [{"process": "serve", **what_is_loaded()}]}


def jobs_record(word: str) -> dict[str, Any]:
    """``{contract, programs: [{program: serve, now_ns, ...}]}`` for one of :data:`RECORD_WORDS`
    (``observability.work_record``)."""
    return {"contract": JOBS_CONTRACT, "programs": [{"program": "serve", **record_work(word)}]}
