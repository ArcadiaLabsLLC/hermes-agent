"""Run a revoke inside the running Hermes, whose open lines it closes, and print its answer here.

Only the serve can close its own connections. The rows are files, so a revoke never waits on it: with no answer the
command removes them here, and an open line is then refused at its next call.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"

AT_ONCE = "at_once"
NEXT_CALL = "next_call"


@dataclass(frozen=True, slots=True)
class OnServe:
    """``code`` when the serve ran it and its answer is printed; else ``None`` and what running it here reaches."""

    code: int | None = None
    takes_effect: str = AT_ONCE


def run_on_serve(verb: list[str], *, args) -> OnServe:
    """Hand ``harness gateway <verb>`` to this root's live serve. This process being the serve is no relay."""

    from agent_runtime.serve import RelayKind, relay_argv

    outcome = relay_argv(["harness", "gateway", *verb, "--json"], client="harness-gateway-revoke")
    if outcome.kind is RelayKind.NO_SERVE:
        return OnServe()
    if outcome.kind is RelayKind.SERVED:
        try:
            envelope = json.loads("\n".join(outcome.lines))
        except ValueError:
            envelope = None
        if isinstance(envelope, dict):
            emit_envelope(envelope, args=args, default_output="json")
            return OnServe(code=int(outcome.code or 0))
    # MUTATION: answer AT_ONCE here and test_a_revoke_the_serve_did_not_answer_still_takes_the_row reddens.
    return OnServe(takes_effect=NEXT_CALL)
