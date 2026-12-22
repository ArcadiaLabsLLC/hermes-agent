"""A provider's own verdict on a request it declined to run, read off the typed error it left.

Holds the statuses that are a refusal (``PROVIDER_REFUSAL_STATUS_CODES``) and the 400 reasons that stay ambiguous
(``AMBIGUOUS_400_FAILURE_REASONS``); the harness-authored refusal's reason and status
(``PROVIDER_UNAVAILABLE_REASON``, ``LOCAL_MODEL_NOT_READY_REASON``, ``PROVIDER_UNAVAILABLE_STATUS_CODE``) and
:func:`refusal_never_left_hermes`; the value object :class:`ProviderRefusal` with its next-step sentence and wire
block; its readers :func:`provider_refusal` and :func:`provider_refusal_from_block`; and the block's whitelist
:func:`safe_provider_refusal`.
"""

from __future__ import annotations

import functools
import time
from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary import number_or_bounded_text, safe_assignment_text, safe_assignment_token, stripped_str

__layer__ = "models"

__all__ = [
    "AMBIGUOUS_400_FAILURE_REASONS",
    "LOCAL_MODEL_NOT_READY_REASON",
    "PROVIDER_REFUSAL_STATUS_CODES",
    "PROVIDER_UNAVAILABLE_REASON",
    "PROVIDER_UNAVAILABLE_STATUS_CODE",
    "ProviderRefusal",
    "provider_refusal",
    "provider_refusal_from_block",
    "refusal_never_left_hermes",
    "safe_provider_refusal",
]

#: HTTP statuses on which the provider has AUTHORED a "this request did not
#: run" answer. Each is a decision the provider made ABOUT the request, before
#: running it: the credential was rejected (401), the account cannot pay (402),
#: it lacks the entitlement (403), the model does not exist for it (404), or the
#: plan/rate budget is spent (429). None of them can leave a half-finished turn
#: on the provider's side, which is exactly what separates them from the
#: genuinely ambiguous failures below.
PROVIDER_REFUSAL_STATUS_CODES = frozenset({401, 402, 403, 404, 429})

#: The harness-authored refusal block's ``reason`` for a turn whose request
#: never left the process (D2.02). ``status_code`` 0 says no HTTP status
#: exists — the provider was never asked — so no consumer can read it as one.
PROVIDER_UNAVAILABLE_REASON = "provider_unavailable"
#: ``LocalLlamaError.reason`` when a picked local model's llama server is off or the model is not loaded.
LOCAL_MODEL_NOT_READY_REASON = "model_not_ready"
PROVIDER_UNAVAILABLE_STATUS_CODE = 0


def refusal_never_left_hermes(block: object) -> bool:
    """A persisted ``provider_refusal`` block the HARNESS authored: the request never left Hermes.

    Keyed on the harness-authored status code (:data:`PROVIDER_UNAVAILABLE_STATUS_CODE`), never on
    the reason: a dependency refusal carries its own ``runtime_dependency_*`` reason and settled
    ``chat_turn_provider_unavailable`` just like ``provider_unavailable`` and ``model_unset``
    (RT-DEPENDENCY-REFUSAL-RESEND-REPLAYS-REFUSED).
    """

    if not isinstance(block, dict):
        return False
    code = block.get("status_code")
    return type(code) is int and code == PROVIDER_UNAVAILABLE_STATUS_CODE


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


@functools.cache
def _unsent_remedies() -> dict[str, str]:
    """``failure_reason`` → what to do, for a named provider whose request never left Hermes.

    One table, not a branch per reason: an expired sign-in (RT-EXPIRED-LOGIN-REFUSAL-UNNAMED), a local
    model not ready (RT-LLAMA-OFF-REFUSAL-NAMES-LLAMA), the chosen credential unusable while one of the
    other kind is saved (review w1118a.69 D1) and a saved key with a hidden character
    (RT-FU-AN-API-KEY-WITH-A-HIDDEN-CONTROL-CHARACTER-IS-REFUSED-WHEN-IT-IS-SAVED)."""
    from agent_runtime.providers import API_KEY_CONTROL_CHARACTER
    from agent_runtime.providers import CHOSEN_CREDENTIAL_UNUSABLE, LOGIN_EXPIRED_REASON

    return {
        LOGIN_EXPIRED_REASON: ("the {provider} sign-in has expired and the request never left Hermes; sign in "
                               "again (`hermes auth add {provider}`)"),
        LOCAL_MODEL_NOT_READY_REASON: ("the local {provider} server is off or its model is not loaded and the "
                                       "request never left Hermes; turn llama on and load the model"),
        CHOSEN_CREDENTIAL_UNUSABLE: ("the {provider} credential chosen for turns cannot be used now and the "
                                     "request never left Hermes; a saved credential of the other kind is not "
                                     "spent unless you switch to it (`runtime.provider.source.set`), or wait "
                                     "for the chosen one to recover"),
        API_KEY_CONTROL_CHARACTER: ("the saved {provider} API key contains a hidden character and the request "
                                    "never left Hermes; save the key again (`hermes auth add {provider}`)"),
    }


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

    missing_packages: tuple[str, ...] = ()
    repair_hint: str | None = None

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

    def next_expected(self, *, now: float | None = None) -> str:
        """What the caller should do next, in one sentence.

        Lives on the value object rather than inline in the CLI lane because
        the answer belongs to the refusal, not to any one lane that reports it
        (the CLI part was also ``exec``'d until lane H1, so prose written there
        was prose no test could read). It
        names the WAIT when the provider named one, and it always says the turn
        needs no ``turn-resolve``, because the single most expensive thing the
        old behaviour did was send operators to that verb.
        """

        if self.repair_hint:
            return (
                f"repair the runtime dependencies: {self.repair_hint}; send a NEW "
                "client_message_id; this turn is settled and needs NO turn-resolve"
            )
        from agent_runtime.providers import MODEL_UNSET_REASON

        if self.status_code == PROVIDER_UNAVAILABLE_STATUS_CODE and self.reason == MODEL_UNSET_REASON:
            return (
                "no model is chosen for this chat and the request never left Hermes; choose a "
                "model for this chat or agent, then send a NEW client_message_id — this turn is "
                "settled and needs NO turn-resolve"
            )
        remedy = _unsent_remedies().get(self.failure_reason or "")
        if self.status_code == PROVIDER_UNAVAILABLE_STATUS_CODE and self.provider and remedy:
            return (f"{remedy.format(provider=self.provider)}, then send a NEW client_message_id — this "
                    "turn is settled and needs NO turn-resolve")
        if self.status_code == PROVIDER_UNAVAILABLE_STATUS_CODE:
            return (
                "no model provider could take this request and it never left Hermes; "
                "configure a provider for this profile (`hermes model`), then send a "
                "NEW client_message_id — this turn is settled and needs NO turn-resolve"
            )
        resets_in = self.resets_in_seconds(now=now)
        wait = ""
        if resets_in is not None:
            wait = f" the provider says it resets in about {_humanize_seconds(resets_in)};"
        reason = f" ({self.reason})" if self.reason else ""
        return (
            f"the model provider refused this request{reason} and it never ran;"
            f"{wait} send a NEW client_message_id once the provider will accept "
            "one — this turn is settled and needs NO turn-resolve"
        )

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
            ("repair_hint", self.repair_hint),
        ):
            if isinstance(value, str) and value.strip():
                block[key] = value.strip()
        if self.missing_packages:
            block["missing_packages"] = list(self.missing_packages)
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


def provider_refusal(exc: BaseException) -> ProviderRefusal | None:
    """The provider's verdict carried on ``exc``, or ``None`` when it has none.

    Reads ``provider_error`` from the native terminal result, passed through
    by ``profile_runner``. Never classifies the exception's prose.

    ``None`` means "not a refusal", and that is the answer for every genuinely
    ambiguous failure: a 5xx, a timeout, a connection reset, a stream that died
    after its first byte. Those settle ``interrupted`` with ``provider_submitted`` (``chat_turn_may_have_run``).
    """

    return provider_refusal_from_block(getattr(exc, "provider_error", None))


def provider_refusal_from_block(block: object) -> ProviderRefusal | None:
    """:func:`provider_refusal` for a bare ``provider_error`` block — the same verdict whether
    the block rides a terminal result or a retry wait the turn is still sitting out
    (``agent_runtime.providers.retry_wait``)."""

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


def _humanize_seconds(seconds: int) -> str:
    """``10795`` -> ``"3 h"``. Coarse on purpose: a provider's reset estimate is
    not precise, and rendering it to the second would claim an accuracy nobody
    has."""

    if seconds < 90:
        return f"{max(seconds, 1)} s"
    if seconds < 5400:
        return f"{round(seconds / 60)} min"
    return f"{round(seconds / 3600)} h"


#: The provider's own verdict on a turn it refused to run
#: (``provider_refusal_verdict.ProviderRefusal.as_dict``), carried onto the record
#: as ONE structured entry — the same treatment the run-budget accounting gets,
#: and for the same reason: flattening it into six text fields would put six
#: more keys in a whitelist that is read as "what a turn record may say".
#:
#: SANITIZED HERE rather than trusted from the caller, because the values
#: originate in a provider's error body — attacker-influenced text on the far
#: side of an HTTP boundary. Only these seven keys are admitted, ``status_code``
#: and ``resets_in_seconds`` are coerced to ints, ``reset_at`` is admitted as a
#: number or a bounded string, and everything else is dropped. Absent stays
#: absent: a field the provider did not speak has no key.
_PROVIDER_REFUSAL_TEXT_FIELDS = {
    "reason": 120,
    "message": 400,
    "provider": 80,
    "model": 120,
    "failure_reason": 80,
}


def safe_provider_refusal(value: Any) -> dict[str, Any] | None:
    """The typed refusal block, or ``None`` when there is nothing readable."""

    if not isinstance(value, dict):
        return None
    try:
        status_code = int(value.get("status_code"))
    except (TypeError, ValueError):
        return None
    # A refusal with no status code is not a refusal — the status IS the
    # provider's verdict, and every consumer branches on it.
    block: dict[str, Any] = {"status_code": status_code}
    for key, limit in _PROVIDER_REFUSAL_TEXT_FIELDS.items():
        text = safe_assignment_text(value.get(key), limit=limit)
        if text:
            block[key] = text
    packages = value.get("missing_packages")
    if isinstance(packages, list):
        safe_packages = [safe_assignment_token(package) for package in packages if isinstance(package, str)]
        safe_packages = list(dict.fromkeys(package for package in safe_packages if package))
        if safe_packages:
            block["missing_packages"] = safe_packages
    hint = safe_assignment_text(value.get("repair_hint"), limit=4000)
    if hint:
        block["repair_hint"] = hint
    reset_at = number_or_bounded_text(value.get("reset_at"), limit=80)
    if reset_at is not None:
        block["reset_at"] = reset_at
    try:
        resets_in = int(value["resets_in_seconds"])
    except (KeyError, TypeError, ValueError):
        resets_in = None
    if resets_in is not None and resets_in > 0:
        block["resets_in_seconds"] = resets_in
    return block
