"""How a verb hands its result to the caller: one payload and its human line, given to the caller's sink.

A verb never prints. Its caller says where the result goes by setting ``args.operation_result_sink``: the
harness CLI sets its one printer (``hermes_cli.harness_parts.operation_result``), a serve method collects
the payload it answers with. No sink is a caller bug, refused at once rather than guessed at.
"""

from __future__ import annotations

from typing import Any

__layer__ = "models"
__all__ = ["report_operation_result"]


def report_operation_result(args: Any, payload: dict, human: str | None = None) -> None:
    """Give ``payload`` (and the line a person reads instead of it) to the sink the caller set on ``args``."""
    sink = getattr(args, "operation_result_sink", None)
    if sink is None:
        raise RuntimeError("operation result has no sink: the caller sets args.operation_result_sink")
    sink(payload, human)
