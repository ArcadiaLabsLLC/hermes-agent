"""A chat turn's and a chat open's refusals on the wire: the turn names its kind, the open its wire code.

Below every verb family that answers one (``chat``, ``channel``, the conversation create), so none of them
reaches into another for the mapping.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.serve import err

__layer__ = "lanes"


def chat_turn_refused(rid: Any, refusal: Any) -> dict:
    """A chat turn's refusal on the wire: the turn names its kind, the serve picks the error code."""

    from agent_runtime.chat_turn import REFUSED_CONFLICT, REFUSED_INVALID, REFUSED_UNAVAILABLE
    from agent_runtime.vocabulary import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS

    code = getattr(refusal, "code", None) or {REFUSED_INVALID: ERR_INVALID_PARAMS, REFUSED_CONFLICT: ERR_CONFLICT,
                                              REFUSED_UNAVAILABLE: ERR_HANDLER_FAILED}[refusal.kind]
    return err(rid, code, refusal.message, refusal.data)
