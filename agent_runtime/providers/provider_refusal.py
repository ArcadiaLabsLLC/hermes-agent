"""The providers feature's one refusal: a closed ``reason``, upstream's operator text and its data. Every provider
verb and read raises it; the RPC methods turn it into the wire's refusal, the text as ``data.detail``."""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.vocabulary import ERR_INVALID_PARAMS, ERR_NOT_FOUND, Refusal, clip_display_text

__layer__ = "models"
__all__ = ["ProviderRefused", "operator_text"]

_ADDRESS = re.compile(r"\b([a-z][a-z0-9+.-]*)://(?:[^\s/?#@]*@)*([^\s/?#@'\"<>)},;]*)\S*", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
#: The value said after a word for a secret, however it is joined: at least six characters with a digit among them.
_NAMED = re.compile(r"""((?:key|token|secret|password|passwd|credential|bearer|code|provided)s?[\s:='"`(<\[]+(?:is\s+)?['"`(<\[]*)"""
                    r"(?=\S*\d)\S{6,}", re.IGNORECASE)
_LONG_WORD = re.compile(r"[\w.~+=-]{20,}")
#: What makes a long word a key of no known maker: a JWT, a UUID, a long run of letters and digits, or capitals, small
#: letters and digits together (a model id has no capitals).
_KEY_LIKE = re.compile(
    r"eyJ|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
    r"|(?<![A-Za-z0-9])(?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{20,}"
    r"|^(?=.*\d)(?=.*[a-z])(?=.*[A-Z])")
#: Upstream's text can be a whole error page: only this much is read.
_READ_CHARS = 2000


def operator_text(said: str) -> str:
    """Upstream's text as any reader may see it: an address keeps its scheme and host alone, a login's email and
    a key of no known shape are hidden, then the shared display masking (keys, tokens, local paths) and its bound."""
    text = said[:_READ_CHARS]
    if len(said) > _READ_CHARS:  # a word cut in two could be half a key nothing knows any more
        text = text[:len(text) - len(re.split(r"\s", text)[-1])]
    text = _EMAIL.sub("[email]", _ADDRESS.sub(r"\1://\2", text))
    text = _LONG_WORD.sub(lambda word: "[REDACTED]" if _KEY_LIKE.search(word[0]) else word[0], text)
    return clip_display_text(_NAMED.sub(r"\1[REDACTED]", text))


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
        self.message = operator_text(message)
        self.detail = self.message or None
        self.data = data
