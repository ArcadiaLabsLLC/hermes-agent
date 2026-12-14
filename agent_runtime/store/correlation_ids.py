"""The correlation-id grammar every event payload and RPC boundary shares: the key, the cap, the
charset and :func:`normalize_correlation_id`, the payload-side fence. Pure — no store, no log.

Kept from the frame's patch-row words when the patch rows went (row
RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL): the id still rides
domain events and RPC replies.
"""

from __future__ import annotations

import re
from typing import Any

__layer__ = "policy"

__all__ = ["CORRELATION_ID_KEY", "CORRELATION_ID_MAX_LEN", "normalize_correlation_id"]

#: The end-to-end correlation key (Plan D / EG-2.3): the one name a producer places into an event payload.
CORRELATION_ID_KEY = "correlation_id"

#: Boundary cap, mirroring the idempotency-key cap discipline
#: (``persona_chat_mints``). A correlation id is a GENERATED token, never
#: operator text, so 64 characters is generous rather than tight.
CORRELATION_ID_MAX_LEN = 64

#: The token charset. Deliberately narrow — the id is minted by a client
#: (`g-<lane>-<micros>-<rand4>`), so anything outside this is either a bug or an
#: attempt to smuggle free text through a diagnostic field. Refused at the RPC
#: boundary and dropped here; never sanitized into a different token, because a
#: repaired id would print a value neither side used.
_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9_.:\-]+$")


def normalize_correlation_id(value: Any) -> str | None:
    """``value`` as a legal correlation token, or ``None``.

    THE payload-side fence. Every producer path funnels through here, so an
    illegal token can never reach an event payload no matter which caller
    threaded it: the RPC boundary REFUSES a bad id out loud (a client bug is
    worth a refusal), and this drops it silently for the in-process callers that
    have no channel to be told on (``agent_create``'s own 200-char validator is
    looser than this cap, so its tokens are re-checked here rather than trusted).

    ``None`` in, ``None`` out — which is what keeps every payload without a
    gesture behind it byte-identical to before this key existed.
    """

    if value is None:
        return None
    if not isinstance(value, str):
        return None
    token = value.strip()
    if not token or len(token) > CORRELATION_ID_MAX_LEN:
        return None
    if not _CORRELATION_ID_RE.match(token):
        return None
    return token
