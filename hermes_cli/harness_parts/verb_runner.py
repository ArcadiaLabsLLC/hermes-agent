"""The CLI verb runner a store-backed ``harness`` verb shares: run, print, or render the refusal.

D1.08. ``persona slots`` and ``workspace slots`` ran the same body — call the
store, print its object envelope, and turn a typed store refusal into
``emit_harness_error(..., message="<reason>: <detail>")``.
Each caller names its refusal types; anything it does not name propagates.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from hermes_cli.harness_parts.errors import emit_harness_error
from agent_runtime.vocabulary import object_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"
__all__ = ["run_refusing_verb"]


def run_refusing_verb(
    args: Any,
    kind: str,
    action: Callable[[], dict[str, Any]],
    *,
    refusals: tuple[type[BaseException], ...],
    plain: tuple[type[BaseException], ...] = (),
    stamp: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> int:
    """Run ``action`` and print its ``kind`` envelope; exit 0.

    A ``refusals`` exception carries ``reason`` and ``detail`` and is rendered as
    ``"<reason>: <detail>"``; a ``plain`` one (an input-shape ``ValueError``, say)
    as its own text under ``invalid_payload``. A refusal spends its own reason word and wire code. Any other exception is not
    this runner's to translate and propagates. ``stamp``, when given, finishes
    the success envelope before it prints (a caller's ``attach_root_observability``).
    """

    try:
        payload = action()
    except refusals as exc:
        return emit_harness_error(exc, args=args, message=f"{exc.reason}: {exc.detail}")
    except plain as exc:
        return emit_harness_error(exc, args=args, code="invalid_payload", message=str(exc))
    envelope = object_envelope(kind, payload)
    emit_envelope(stamp(envelope) if stamp else envelope, args=args, default_output="json")
    return 0
