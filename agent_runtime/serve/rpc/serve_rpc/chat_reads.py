"""The chat reads: an agent's chats as lean rows, one chat by id, and one agent's chat trace."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_NOT_FOUND, RpcContext, err
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.serve.rpc.serve_rpc.read_frames import (
    Refused, bad_param, client_scope_param, detail_read, id_param, list_read, params_refused,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_persona_chat_get",
    "_runtime_persona_chat_list",
    "_runtime_persona_chat_trace",
]


@method("runtime.persona.chat.list", tier=TIER_READ)
def _runtime_persona_chat_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """An agent's chats as lean rows, newest first (unscoped: the 5 newest of every agent's)."""

    method_name = "runtime.persona.chat.list"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, instance_id = id_param(params, "persona_instance_id", required=False)
    if not good:
        return bad_param(rid, "persona_instance_id")
    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")

    def read() -> dict:
        from agent_runtime.chats import read_persona_chat_list

        return {"chats": read_persona_chat_list(persona_instance_id=instance_id, client_scope=asker)}

    return list_read(rid, {}, context, method_name, read)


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
        from agent_runtime.chats import read_persona_chat

        chat = read_persona_chat(session_id, client_scope=asker)
        if chat is None:
            raise Refused(err(rid, ERR_NOT_FOUND, "No such chat.",
                               {"reason": "session_not_found", "session_id": session_id}))
        return chat

    return detail_read(rid, context, method_name, "chat", "session_id", session_id, read)


@method("runtime.persona.chat.trace", tier=TIER_READ)
def _runtime_persona_chat_trace(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One agent's chat trace: the frame's ``persona_chat_trace`` row for it (tool and progress entries)."""

    method_name = "runtime.persona.chat.trace"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, instance_id = id_param(params, "persona_instance_id", required=True)
    if not good:
        return bad_param(rid, "persona_instance_id")
    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")

    def read() -> dict | None:
        from agent_runtime.chats import read_owned_persona_chat_trace

        trace, refused = read_owned_persona_chat_trace(instance_id, asker)
        if refused is not None:
            reason = str(refused["error_kind"])
            raise Refused(err(rid, ERR_CONFLICT if reason == "conversation_owner_changed" else ERR_HANDLER_FAILED,
                               refused["error"], {"reason": reason}))
        return trace

    return detail_read(rid, context, method_name, "trace", "persona_instance_id", instance_id, read)
