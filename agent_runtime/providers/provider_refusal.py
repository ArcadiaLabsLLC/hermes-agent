"""The providers feature's one refusal: a closed ``reason``, upstream's operator text and its data. Every provider
verb and read raises it; the RPC methods turn it into the wire's refusal, the text as ``data.detail``."""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.vocabulary import ERR_INVALID_PARAMS, ERR_NOT_FOUND, Refusal, clip_display_text

__layer__ = "models"
__all__ = ["ProviderRefused"]

_ADDRESS = re.compile(r"\b([a-z][a-z0-9+.-]*)://(?:[^\s/?#@]*@)*([^\s/?#@'\"<>)},;]*)\S*", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
#: Keys whose maker has no known shape: a long run of letters and digits (with dashes only when it mixes capitals in,
#: so a model id stays), a UUID, and a value with a digit said right after "key:" or "token:".
_SHAPELESS = re.compile(
    r"\b(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{20,}\b"
    r"|\b(?=[\w-]*\d)(?=[\w-]*[a-z])(?=[\w-]*[A-Z])[A-Za-z0-9_-]{20,}"
    r"|\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b"
    r"|(?i:(?<=key: )|(?<=token: )|(?<=secret: )|(?<=password: )|(?<=provided: ))(?=\S*\d)\S+")


def _operator_text(said: str) -> str:
    """Upstream's text as any reader may see it: an address keeps its scheme and host alone, a login's email and
    a key of no known shape are hidden, then the shared display masking (keys, tokens, local paths) and its bound."""
    text = _ADDRESS.sub(r"\1://\2", said)
    return clip_display_text(_SHAPELESS.sub("[REDACTED]", _EMAIL.sub("[email]", text)))


class ProviderRefused(Refusal):
    """A refusal with a closed ``reason``; ``message`` is upstream's operator text, masked here, once, for every
    reader; ``detail`` is the same on the wire, absent when upstream said nothing.

    A reason that names a bad request is ``-32602``, one that names an agent or credential this runtime cannot
    answer for is ``4001``, any other (a state of the home, a failed operation) its spelling's ``4090``."""

    wire_codes = {**dict.fromkeys(
        ("provider_unknown", "auth_mode_unsupported", "auth_mode_unknown", "base_url_invalid", "source_unsupported",
         "source_unknown", "no_key_var", "empty_secret", "api_key_control_character"), ERR_INVALID_PARAMS),
        **dict.fromkeys(("agent_unknown", "credential_unknown"), ERR_NOT_FOUND)}

    def __init__(self, reason: str, message: str = "", **data: Any) -> None:
        super().__init__(reason)
        self.reason = reason
        self.message = _operator_text(message)
        self.detail = self.message or None
        self.data = data
