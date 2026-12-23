"""The words of the delegation defaults' two methods: their parameters, refusals and request check."""
from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from agent_runtime.vocabulary import Refusal as WireRefusal

__layer__ = "models"

VERSION = 1
REQUIRED_PARAMS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "settings": (), "settings.set": ("expected_generation", "expected_revision", "changes"),
})
OPERATIONS = tuple(REQUIRED_PARAMS)
# A write whose outcome a lost reply cannot prove either way.
WRITES = ("settings.set",)


class Refusal(StrEnum):
    WRONG_OWNER = "subagent_owner_changed"
    STALE = "subagent_reference_stale"
    INVALID = "subagent_request_invalid"
    UNAVAILABLE = "subagent_unavailable"
    UNKNOWN = "subagent_outcome_unknown"
    MANAGED = "subagent_setting_managed"


class SubagentError(WireRefusal, ValueError):
    def __init__(self, reason: Refusal):
        self.reason = reason
        super().__init__(reason.value)


def validate_request(operation: str, params: dict) -> None:
    if operation not in OPERATIONS:
        raise SubagentError(Refusal.INVALID)
    required = REQUIRED_PARAMS[operation]
    for key, limit in (("expected_generation", 512), ("expected_revision", 128)):
        value = params.get(key)
        if value is None and key not in required:
            continue
        if not isinstance(value, str) or not value or len(value) > limit:
            raise SubagentError(Refusal.INVALID)
    changes = params.get("changes")
    if ("changes" in required) != (changes is not None) or not isinstance(changes, dict | None):
        raise SubagentError(Refusal.INVALID)
