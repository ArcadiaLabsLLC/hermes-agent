"""The messaging vocabularies: the apps a bot can be on and every refusal, as enums."""

from __future__ import annotations

from enum import StrEnum

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, Refusal

__layer__ = "models"
__all__ = ["MessagingRefused", "Platform", "Reason", "platform_of"]


class Platform(StrEnum):
    """The apps whose adapter has a gate of ours in front (``guard.GATES``); no other is ever connected."""

    TELEGRAM = "telegram"
    DISCORD = "discord"
    SLACK = "slack"


class Reason(StrEnum):
    INVALID = "invalid_request"
    UNKNOWN_PLATFORM = "unknown_platform"
    UNKNOWN_INSTANCE = "unknown_instance"
    UNKNOWN_WORKSPACE = "unknown_workspace"
    BUSY = "agent_busy"
    NO_PROFILE = "profile_missing"
    TOKEN_INVALID = "token_invalid"
    UNAVAILABLE = "messaging_unavailable"


class MessagingRefused(Refusal):
    """A typed refusal. ``detail`` names the offending FIELD, never its value (a token is a value)."""

    wire_codes = {
        "unknown_platform": ERR_INVALID_PARAMS, "token_invalid": ERR_INVALID_PARAMS, "unknown_instance": ERR_NOT_FOUND,
        "profile_missing": ERR_INVALID_PARAMS, "messaging_unavailable": ERR_HANDLER_FAILED,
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
