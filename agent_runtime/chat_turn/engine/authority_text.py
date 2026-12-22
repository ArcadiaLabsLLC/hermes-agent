"""What a chat message may do on upstream's session authority: be read, never be run.

Upstream runs a submitted text its parser reads as a slash command (``/yolo`` turns auto-approve on), and
``prompt.submit`` has no field that says "these are words". One seam in
``gateway/session_ingress.py::_execute_claimed`` hands each row's event here, so the text reaches the model as it was
written: a person's at Eternia's composer, a paired device's, a schedule an agent wrote. Commands keep their own calls
(``slash.exec``, ``command.dispatch``, ``config.set``).

Who started the owner does not decide it: a sender attaches to whichever owner already runs, a terminal's too. A
command stays one only for a person at upstream's own terminal or Desktop, which mark what they submit with their
``surface`` (Eternia never does), in every chat, and for an unmarked local client in a plain hermes chat. Whatever
cannot be shown to be that is words.
"""

from __future__ import annotations

import logging
import os
from typing import Any

__layer__ = "lanes"
__all__ = ["take_as_words"]

logger = logging.getLogger(__name__)


def take_as_words(event: Any, authority: Any, ref: Any, row: dict[str, Any]) -> None:
    """Take the gateway's command reading off ``event`` (upstream's own switch for a producer's text), unless
    ``row``, the admission it answers, is a person's own typing in hermes."""

    # MUTATION: ask only launcher_spawned and test_authority_text's senders each turn auto-approve on.
    if not _typed_in_hermes(authority, ref, row):
        event.allow_gateway_control = False


def _typed_in_hermes(authority: Any, ref: Any, row: dict[str, Any]) -> bool:
    """No signed subject sent it (a paired device, a monitor, another install; upstream makes a person's own sign-in
    the machine's owner) and no automation wrote it; and it carries a hermes client's mark, or is in a chat no agent,
    account or monitor holds, in an owner Eternia did not start (every Eternia chat is stamped before its first
    prompt; an old one carries the same keys)."""

    from gateway.session_identity import parse_authenticated_subject
    from gateway.session_ingress import row_turn_author
    from gateway.session_persistence import authority_persistence
    from gateway.session_policy import policy_for_source
    from persistence.authority.vocabulary import REPLY_SURFACES

    from agent_runtime.chats import chat_is_held
    from agent_runtime.install_roots import launcher_spawned

    try:
        policy = policy_for_source(authority.runner, authority.sessions[ref.session_id].source)
        signed = parse_authenticated_subject(row["principal_id"])
        if (signed is not None and signed[0]) or row_turn_author(policy, row) is not None:
            return False
        if (row["payload"].get("surface_v1") or {}).get("surface") in REPLY_SURFACES:
            return True
        return not launcher_spawned(os.environ) and not chat_is_held(authority_persistence(authority), ref.session_id)
    except Exception:
        logger.warning("whose message this is cannot be read; it is taken as words", exc_info=True)
        return False
