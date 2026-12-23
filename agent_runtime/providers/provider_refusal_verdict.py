"""A provider's own verdict on a request it declined to run, read off the typed error it left.

Holds the statuses that are a refusal (``PROVIDER_REFUSAL_STATUS_CODES``) and the 400 reasons that stay ambiguous
(``AMBIGUOUS_400_FAILURE_REASONS``); the word for a turn no provider could take (``PROVIDER_UNAVAILABLE_REASON``);
the value object :class:`ProviderRefusal` with its wire block; and its reader :func:`provider_refusal_from_block`.
"""

from __future__ import annotations

import functools
import time
from dataclasses import dataclass

from agent_runtime.vocabulary import stripped_str

__layer__ = "models"

__all__ = [
    "AMBIGUOUS_400_FAILURE_REASONS",
    "PROVIDER_REFUSAL_STATUS_CODES",
    "PROVIDER_UNAVAILABLE_REASON",
    "ProviderRefusal",
    "provider_refusal_from_block",
]

#: HTTP statuses on which the provider has AUTHORED a "this request did not
#: run" answer. Each is a decision the provider made ABOUT the request, before
#: running it: the credential was rejected (401), the account cannot pay (402),
#: it lacks the entitlement (403), the model does not exist for it (404), or the
#: plan/rate budget is spent (429). None of them can leave a half-finished turn
#: on the provider's side, which is exactly what separates them from the
#: genuinely ambiguous failures below.
PROVIDER_REFUSAL_STATUS_CODES = frozenset({401, 402, 403, 404, 429})

#: The word for a turn whose request never left the process: no provider was asked.
PROVIDER_UNAVAILABLE_REASON = "provider_unavailable"
#: A 400 is the one status that is a refusal on the WIRE and not a refusal in
#: MEANING. These classified reasons say the request as SENT was malformed or
#: oversized — the harness can repair and re-send it, and the operator has
#: nothing to wait for — so calling them "the provider refused you" would
#: over-claim. A 400 the harness could not classify at all stays ambiguous for
#: the same reason: over-approximating toward ``chat_turn_may_have_run`` costs an
#: operator one honest "I cannot prove this", while over-approximating the
#: other way tells them their plan is out of usage when it is not.
AMBIGUOUS_400_FAILURE_REASONS = frozenset(
    {
        "context_overflow",
        "payload_too_large",
        "image_too_large",
        "invalid_encrypted_content",
        "multimodal_tool_content_unsupported",
        "format_error",
    }
)


#: Below this, a ``reset_at`` number is read as a DURATION in seconds; at or
#: above it, as a UNIX epoch. 10^9 seconds is ~31.7 years as a duration and
#: 2001-09-09 as an epoch, so no real value is ambiguous. Both shapes genuinely
#: arrive: ``extract_api_error_context`` computes ``time.time() + retry_after``
#: (epoch) for a ``Retry-After`` header, and forwards ``x-ratelimit-reset``
#: verbatim, which providers send as either.
_RESET_AT_EPOCH_FLOOR = 1_000_000_000
#: At or above this, an epoch is in MILLISECONDS (10^12 ms is 2001-09-09; as seconds it is
#: ~31,700 years out). Some providers send ``x-ratelimit-reset`` in ms, and read as seconds it
#: became a reset tens of millennia away — which ``reset_outlasts_retries`` would act on.
_RESET_AT_EPOCH_MS_FLOOR = 1_000_000_000_000


@dataclass(frozen=True, slots=True)
class ProviderRefusal:
    """The provider's own verdict on a request it declined to run.

    Every field is READ from the typed error context the transport already
    builds (``agent.agent_runtime_helpers.extract_api_error_context``), never
    parsed out of the formatted one-liner. ``reason`` is the provider's OWN
    spelling (``usage_limit_reached``, ``insufficient_quota``, …) because the
    consumer that renders it must switch on a code, not match English — the
    same rule the launcher's ``MissionChatErrorKind`` follows one repo over.
    """

    status_code: int
    reason: str | None = None
    message: str | None = None
    #: The provider's reset marker, verbatim: a UNIX epoch, a duration in
    #: seconds, or an ISO-8601 timestamp. Kept raw so a reader can see what was
    #: said; ``resets_in_seconds`` is the derived, comparable form.
    reset_at: object = None
    provider: str | None = None
    model: str | None = None
    #: The harness's own classification of the same error
    #: (``agent.error_classifier.FailoverReason``), when the failing lane
    #: recorded one. Read ONLY to keep an ambiguous 400 ambiguous — never to
    #: choose copy, which is ``reason``'s job.
    failure_reason: str | None = None

    def resets_in_seconds(self, *, now: float | None = None) -> int | None:
        """Whole seconds until the refusal lifts, or ``None`` when unknown.

        ``None`` means the provider said nothing about a reset, or said
        something unreadable, or named a moment already past. All three must
        reach a reader as absence — a zero here would render as "it resets in
        about 0 h", which is a sentence nobody said.
        """

        delta = _reset_delta_seconds(self.reset_at, now=now)
        if delta is None or delta <= 0:
            return None
        return int(delta)

    def as_dict(self, *, now: float | None = None) -> dict[str, object]:
        """The wire block. Absent stays absent: a field the provider did not
        speak has no key, so no consumer can mistake a default for a fact."""

        block: dict[str, object] = {"status_code": self.status_code}
        for key, value in (
            ("reason", self.reason),
            ("message", self.message),
            ("provider", self.provider),
            ("model", self.model),
            ("failure_reason", self.failure_reason),
        ):
            if isinstance(value, str) and value.strip():
                block[key] = value.strip()
        if self.reset_at not in (None, ""):
            block["reset_at"] = self.reset_at
        resets_in = self.resets_in_seconds(now=now)
        if resets_in is not None:
            block["resets_in_seconds"] = resets_in
        return block


def _reset_delta_seconds(value: object, *, now: float | None = None) -> float | None:
    """Seconds from ``now`` to ``value``, for the three shapes providers send."""

    if value is None:
        return None
    return _reset_delta(value, time.time() if now is None else now)


@functools.singledispatch
def _reset_delta(value: object, moment: float) -> float | None:
    """A shape no provider sends (and ``bool``, below) has no reset."""

    return None


@_reset_delta.register
def _(value: bool, moment: float) -> float | None:
    return None


@_reset_delta.register(int)
@_reset_delta.register(float)
def _(value: int | float, moment: float) -> float | None:
    number = float(value)
    if number >= _RESET_AT_EPOCH_MS_FLOOR:
        number /= 1000.0
    return number - moment if number >= _RESET_AT_EPOCH_FLOOR else number


@_reset_delta.register
def _(value: str, moment: float) -> float | None:
    text = value.strip()
    if not text:
        return None
    try:
        return _reset_delta(float(text), moment)
    except ValueError:
        pass
    from datetime import datetime

    try:
        return datetime.fromisoformat(text).timestamp() - moment
    except ValueError:
        return None


def provider_refusal_from_block(block: object) -> ProviderRefusal | None:
    """The provider's verdict in a ``provider_error`` block (``agent_runtime.providers.retry_wait``), or ``None``.

    ``None`` means "not a refusal", and that is the answer for every ambiguous failure: a 5xx, a timeout, a
    connection reset, a stream that died after its first byte. Never classifies prose."""

    if not isinstance(block, dict):
        return None
    try:
        status_code = int(block.get("status_code"))
    except (TypeError, ValueError):
        return None
    failure_reason = stripped_str(block.get("failure_reason"))
    if status_code not in PROVIDER_REFUSAL_STATUS_CODES:
        if status_code != 400:
            return None
        if failure_reason is None or failure_reason in AMBIGUOUS_400_FAILURE_REASONS:
            return None
    return ProviderRefusal(
        status_code=status_code,
        reason=stripped_str(block.get("reason")),
        message=stripped_str(block.get("message")),
        reset_at=block.get("reset_at"),
        provider=stripped_str(block.get("provider")),
        model=stripped_str(block.get("model")),
        failure_reason=failure_reason,
    )
