"""What a person sets on a chat while its reply ends is kept.

Upstream ends a turn by reading the chat's row and writing its whole ``model_config`` back with the model that answered
in it (``GatewayTurnPrepareMixin._sync_session_model_from_agent``). Whatever was saved in between was gone, though the
person was told it is saved. Every fact of a chat is saved under the chat's config lock (``chat_settings.chat_facts``),
so that read and write are held under it too.
"""

from __future__ import annotations

import functools
import logging
from contextlib import ExitStack

__layer__ = "lanes"
__all__ = ["keep_facts_while_a_turn_ends"]

logger = logging.getLogger(__name__)

#: A fact is saved in milliseconds. Past this the model goes unrecorded; the next turn finds that and records it.
_WAIT_SECONDS = 2.0


def keep_facts_while_a_turn_ends() -> None:
    """Wrap it in this process, once."""
    from gateway.run_turn_prepare import GatewayTurnPrepareMixin

    upstream = GatewayTurnPrepareMixin._sync_session_model_from_agent
    if hasattr(upstream, "_upstream"):
        return

    @functools.wraps(upstream)
    def sync(self, session_id, agent):
        from agent_runtime.store import chat_root_config_lock

        if not session_id:
            return
        with ExitStack() as held:
            try:
                # MUTATION: leave it out and test_what_a_person_sets_while_a_reply_ends_is_kept loses the scene.
                held.enter_context(chat_root_config_lock(str(session_id), wait_seconds=_WAIT_SECONDS))
            except Exception:
                logger.warning("the model chat %s ran on is not recorded: its settings are being saved", session_id,
                               exc_info=True)
                return
            upstream(self, session_id, agent)

    sync._upstream = upstream
    GatewayTurnPrepareMixin._sync_session_model_from_agent = sync
