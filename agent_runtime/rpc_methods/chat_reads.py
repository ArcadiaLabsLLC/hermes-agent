"""One chat, read by its id."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve_methods import ERR_NOT_FOUND, RpcContext, err
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.read_frames import (
    Refused, bad_param, client_scope_param, detail_read, id_param, params_refused,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_persona_chat_get",
]


@method("runtime.persona.chat.get", tier=TIER_READ)
def _runtime_persona_chat_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One chat by its id alone: ``{chat}``, its list row plus ``persona_id`` and ``workspace_id``;
    ``session_not_found`` when no chat has that id or the asking account may not open it."""

    method_name = "runtime.persona.chat.get"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, session_id = id_param(params, "session_id", required=True)
    if not good:
        return bad_param(rid, "session_id")
    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")

    def read() -> dict:
        from agent_runtime.chat_history import read_persona_chat

        chat = read_persona_chat(session_id, client_scope=asker)
        if chat is None:
            raise Refused(err(rid, ERR_NOT_FOUND, "No such chat.",
                               {"reason": "session_not_found", "session_id": session_id}))
        return chat

    return detail_read(rid, context, method_name, "chat", "session_id", session_id, read)
