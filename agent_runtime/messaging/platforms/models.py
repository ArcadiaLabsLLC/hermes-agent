"""The messaging vocabularies: the platforms the fork carries and every refusal, as enums."""

from __future__ import annotations

from enum import StrEnum

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, Refusal

__layer__ = "models"
__all__ = ["MessagingRefused", "Platform", "Reason", "platform_of"]


class Platform(StrEnum):
    """v1 carries Telegram alone (plan §2.1); each later platform is one member and one transport."""

    TELEGRAM = "telegram"


class Reason(StrEnum):
    INVALID = "invalid_request"
    UNKNOWN_PLATFORM = "unknown_platform"
    UNKNOWN_INSTANCE = "unknown_instance"
    TOKEN_INVALID = "token_invalid"
    UNAVAILABLE = "messaging_unavailable"
    #: The bridge's drops (M3/M4): a platform user with no operator row; a ``/persona`` naming no instance.
    UNKNOWN_OPERATOR = "unknown_operator"
    UNKNOWN_PERSONA = "unknown_persona"
    #: The status feed's subscription: a connection that cannot take pushes; one whose last update is unsent.
    NO_PUSH_CHANNEL = "no_push_channel"
    SUBSCRIPTION_BUSY = "subscription_busy"


class MessagingRefused(Refusal):
    """A typed refusal. ``detail`` names the offending FIELD, never its value (a token is a value)."""

    wire_codes = {
        "unknown_platform": ERR_INVALID_PARAMS, "token_invalid": ERR_INVALID_PARAMS, "unknown_instance": ERR_NOT_FOUND,
        "messaging_unavailable": ERR_HANDLER_FAILED, "no_push_channel": ERR_HANDLER_FAILED,
        "subscription_busy": ERR_HANDLER_FAILED,
    }

    def __init__(self, reason: Reason, detail: str = "") -> None:
        super().__init__(f"{reason.value}: {detail}" if detail else reason.value)
        self.reason = reason
        self.detail = detail


def platform_of(value: object) -> Platform:
    try:
        return Platform(str(value or "").strip().lower())
    except ValueError:
        raise MessagingRefused(Reason.UNKNOWN_PLATFORM, "platform") from None
