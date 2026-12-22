"""The account Eternia acts for on one connection to the session owner, which holds that connection to its own chats.

This computer's Eternia connects as the machine's owner, whoever is signed in to it, and its chat calls name no account.
So each connection says once, for good, whose it is (:data:`ACTS`), and from then on a call on another account's chat
is refused by the one owner rule (``ChatRecord.require_owner``), as every call that named an account always was. One
that never says it, or says none, keeps the operator's reach. A paired device's connection is held by its own gate.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from typing import Any

from agent_runtime.chats.sessions.authority_chat_owner import _named_account
from agent_runtime.chats.sessions.chat_record import open_chat
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError

__layer__ = "lanes"
__all__ = ["hold_connections_to_their_account"]

logger = logging.getLogger(__name__)

#: ``{client_scope}`` -> the same: the account's digest, or null when nobody is signed in.
ACTS = "plugin.eternia-harness.chat_owner.acting"
_ACCOUNT = "_eternia_account"


def hold_connections_to_their_account() -> None:
    """Called by the eternia-harness plugin's registration in a session owner, a phone's too. Once a process."""
    from gateway.session_controls import AuthorityConnection

    dispatch = AuthorityConnection.dispatch
    if hasattr(dispatch, "__wrapped__"):
        return

    @functools.wraps(dispatch)
    async def held(self, request):
        params = request.get("params")
        params = params if isinstance(params, dict) else {}
        try:
            if request.get("method") == ACTS:
                account = _named_account(params)
                # MUTATION: let it change and the same test's open window goes over to the other account.
                if getattr(self, _ACCOUNT, account) != account:
                    raise ConversationOwnerError("account_already_named")
                setattr(self, _ACCOUNT, account)
                return {"jsonrpc": "2.0", "id": request.get("id"), "result": {"client_scope": account}}
            chat, account = params.get("session_id"), getattr(self, _ACCOUNT, None)
            if account is not None and isinstance(chat, str) and chat:
                # MUTATION: skip it and test_a_connection_that_names_its_account writes in the other account's chat.
                await asyncio.to_thread(_require_its_own, chat, account)
        except ConversationOwnerError as refused:
            return {"jsonrpc": "2.0", "id": request.get("id"), "error": {
                "code": 4001, "message": refused.reason, "data": {"reason": refused.reason}}}
        return await dispatch(self, request)

    AuthorityConnection.dispatch = held


def _require_its_own(session_id: str, account: str) -> None:
    try:
        with open_chat(session_id) as (chat, _db):
            if not chat.unstamped:  # just made: nobody's until its maker stamps it or takes it back
                chat.require_owner(account)
    except ConversationOwnerError:
        raise
    except Exception as unread:
        # No agent's chat: the owner's own answer says so. A store that does not read names no owner, so nothing passes.
        if getattr(unread, "reason", None) != "session_not_found":
            logger.warning("whose chat %s is could not be read", session_id, exc_info=True)
            raise ConversationOwnerError("conversation_owner_unreadable") from unread
