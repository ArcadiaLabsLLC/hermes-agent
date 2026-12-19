"""``ROW_ENDINGS`` — a batch lane row's ending, written to its board as the one source write it is."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.work.boards.work_store.executor import CAUSE_OUT_OF_TIME, RowEnding, Verdict
from agent_runtime.work.boards.work_store.grammar import RowRef, Status
from agent_runtime.work.boards.work_store.source import Claimant, WorkSource

__layer__ = "lanes"
__all__ = ["ROW_ENDINGS"]

#: A row's ending → the one SOURCE write it is (the W3 engine's ``WRITE_BACKS``, over the contract).
ROW_ENDINGS: dict[Verdict, Callable[[WorkSource, RowRef, Claimant, RowEnding], Any]] = {
    Verdict.DONE: lambda src, ref, who, e: src.done(ref, who, e.result or "done", commit=e.commit),
    Verdict.BLOCKED: lambda src, ref, who, e: src.block(ref, who, e.question or "the lane asked no question",
                                                        e.recommend),
    Verdict.STOPPED: lambda src, ref, who, e: src.release(ref, who, Status.DEFERRED,
                                                          f"stopped — {e.reason or 'no reason given'}"),
    Verdict.FAILED: lambda src, ref, who, e: src.release(
        ref, who, Status.NEEDS_PLAN,
        f"batch lane {'ran out of time' if e.cause == CAUSE_OUT_OF_TIME else 'ended without a readable work_report'}"
        f" ({e.reason or 'no detail'})"),
}
