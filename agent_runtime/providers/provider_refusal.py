"""The providers feature's one refusal: a closed ``reason``, upstream's operator text and its data. Every provider
verb and read raises it; the RPC methods turn it into the wire's refusal."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import ERR_INVALID_PARAMS, ERR_NOT_FOUND, Refusal

__layer__ = "models"
__all__ = ["ProviderRefused"]


class ProviderRefused(Refusal):
    """A refusal with a closed ``reason``; ``message`` is upstream's operator text.

    A reason that names a bad request is ``-32602``, one that names an agent or credential this runtime cannot
    answer for is ``4001``, any other (a state of the home, a failed operation) its spelling's ``4090``."""

    wire_codes = {**dict.fromkeys(
        ("provider_unknown", "auth_mode_unsupported", "auth_mode_unknown", "base_url_invalid", "source_unsupported",
         "source_unknown", "no_key_var", "empty_secret", "api_key_control_character"), ERR_INVALID_PARAMS),
        **dict.fromkeys(("agent_unknown", "credential_unknown"), ERR_NOT_FOUND)}

    def __init__(self, reason: str, message: str = "", **data: Any) -> None:
        super().__init__(reason)
        self.reason = reason
        self.message = message
        self.data = data
