"""Name a failed mission-chat turn: the wall budget, then the provider's verdict, then the failure table.

Holds :func:`classify_turn_failure` and ``wall_budget_exceeded``, the wall-budget fact it asks first.
"""

from __future__ import annotations

from dataclasses import replace

from agent_runtime.chat_turn.engine.mission_chat_outcome import (
    _FAILURE_TABLE,
    PROVIDER_REFUSED_OUTCOME,
    PROVIDER_UNAVAILABLE_OUTCOME,
    REQUEST_UNSENT_OUTCOME,
    ChatErrorKind,
    ExecutionState,
    TurnOutcome,
)
from agent_runtime.providers import (
    PROVIDER_UNAVAILABLE_REASON,
    PROVIDER_UNAVAILABLE_STATUS_CODE,
    ProviderRefusal,
    provider_refusal_verdict,
)
from agent_runtime.vocabulary import stripped_str

__layer__ = "models"
__all__ = ["classify_turn_failure", "wall_budget_exceeded"]

def wall_budget_exceeded(exc: BaseException, *, provider_submitted: bool) -> bool:
    """Did ``exc`` end this turn on its declared WALL budget?

    Requires all three: the provider boundary was crossed, the exception is the
    runner's budget signal, and it carries the typed ``wall_budget`` projection
    (a non-wall trip — api calls, tokens, read/search loops — leaves it unset
    and settles ``interrupted`` with ``provider_submitted`` instead).
    """

    if not provider_submitted:
        return False
    from agent_runtime.chat_turn.engine.profile_runner.errors import RunBudgetExceeded

    return bool(isinstance(exc, RunBudgetExceeded) and getattr(exc, "wall_budget", None))


def classify_turn_failure(
    exc: BaseException, *, provider_submitted: bool, request_started: bool = True,
    request_dispatched: bool | None = None, request_unsent: bool = False,
) -> TurnOutcome:
    """Name a failed mission-chat turn. Pure: reads ``exc``, writes nothing.

    Order of authority, and it is the whole design: a wall-budget death is what
    the HARNESS knows, a refusal is what the PROVIDER said, and the boolean
    table is what is left when neither spoke. The budget is asked first because
    a turn killed at its own deadline never received a provider answer at all —
    whatever the request would have done is moot once we stopped waiting.

    ``request_started`` is the PHASE evidence (D2.02): did the request leave
    the process? ``provider_submitted`` is set when the boundary is journaled,
    BEFORE the provider is resolved, so on its own it cannot tell "the answer
    was lost" from "there was nobody to ask". A boundary crossed with no
    request started is a known, terminal ``provider_unavailable``. The default
    is the conservative answer for a caller with no phase evidence: assume the
    request may have started, which keeps ``chat_turn_may_have_run`` honest.

    ``request_dispatched`` is independent positive send/reply evidence, never a
    timing-mark read. When explicitly false, a typed ProviderNotConfiguredError
    (agent construction refused) can settle unavailable even after agent-ready.
    Generic failures retain uncertainty; true dispatch evidence always wins.

    ``request_unsent`` is the POSITIVE "nothing left" fact (RT-PROVIDER-REQUEST-START, ruled
    2026-10-21): every physical attempt rode a transport ``install_transport_phase_trace``
    hooked, the hook saw it, and no request body was sent
    (``transport_dispatch_evidence.TransportAttempts.proven_unsent``). Never inferred from an
    absent ``request_sent``. It settles :data:`REQUEST_UNSENT_OUTCOME`.
    """

    from agent_runtime.providers import ChatModelUnsetError, ProviderDependencyError

    if getattr(exc, "error_kind", None) == ChatErrorKind.CHAT_BUSY and request_dispatched is not True:
        return TurnOutcome(ExecutionState.REJECTED, ChatErrorKind.CHAT_BUSY)
    if isinstance(exc, ChatModelUnsetError):
        return replace(
            PROVIDER_UNAVAILABLE_OUTCOME,
            provider_refusal=ProviderRefusal(
                status_code=PROVIDER_UNAVAILABLE_STATUS_CODE, reason=exc.reason,
                message=stripped_str(str(exc)), provider=exc.provider,
            ),
        )
    if isinstance(exc, ProviderDependencyError):
        return replace(
            PROVIDER_UNAVAILABLE_OUTCOME,
            provider_refusal=ProviderRefusal(
                status_code=PROVIDER_UNAVAILABLE_STATUS_CODE,
                reason=exc.reason, message=stripped_str(str(exc)), provider=exc.provider,
                model=exc.model, missing_packages=exc.missing_packages,
                repair_hint=exc.repair_hint,
            ),
        )
    budget_tripped = wall_budget_exceeded(exc, provider_submitted=provider_submitted)
    if provider_submitted and not budget_tripped:
        refusal = provider_refusal_verdict.provider_refusal(exc)
        if refusal is not None:
            return replace(PROVIDER_REFUSED_OUTCOME, provider_refusal=refusal)
        from agent.auxiliary_unavailable import ProviderNotConfiguredError

        # Agent-ready is a handoff, before assembly/dispatch. This typed setup
        # exception guarantees construction refused; generic failures do not.
        # Positive send/response evidence always wins over the exception type.
        if request_dispatched is not True and (
            not request_started or (
                request_dispatched is False and isinstance(exc, ProviderNotConfiguredError)
            )
        ):
            # The provider init resolved and found unusable rides the exception (agent_init names
            # it, and an expired sign-in as the credentials reason): the console names that
            # provider's sign-in door, not "no provider is configured"
            # (RT-EXPIRED-LOGIN-REFUSAL-UNNAMED).
            return replace(
                PROVIDER_UNAVAILABLE_OUTCOME,
                provider_refusal=ProviderRefusal(
                    status_code=PROVIDER_UNAVAILABLE_STATUS_CODE,
                    reason=PROVIDER_UNAVAILABLE_REASON,
                    message=stripped_str(str(exc)),
                    provider=stripped_str(getattr(exc, "provider", None)),
                    failure_reason=stripped_str(getattr(exc, "credentials_reason", None)
                                                or getattr(exc, "failure_reason", None)),
                ),
            )
        if request_dispatched is not True and request_unsent:
            return replace(
                REQUEST_UNSENT_OUTCOME,
                provider_refusal=ProviderRefusal(
                    status_code=PROVIDER_UNAVAILABLE_STATUS_CODE,
                    reason=PROVIDER_UNAVAILABLE_REASON,
                    message=stripped_str(str(exc)),
                ),
            )
    return _FAILURE_TABLE[(budget_tripped, provider_submitted)]
