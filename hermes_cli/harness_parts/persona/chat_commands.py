"""``persona instance open-chat`` and ``persona chat delete``: read the words, call the chats door, print.

The open and the delete are the chats feature's (``agent_runtime.chats``: ``open_persona_chat``,
``delete_chat``); each verb here only reads its flags into the door's ask and prints the answer's row
(``--json``) or its plain line, through the one persona-verb printer (a sink on *args* when the serve's argv
lane runs the verb).
"""

from __future__ import annotations

from agent_runtime.chat_turn import emit_persona_verb_payload

__layer__ = "lanes"
__all__ = ["_cmd_persona_chat_delete", "_cmd_persona_instance_open_chat"]


def _print(args, answer) -> int:
    emit_persona_verb_payload(args, answer.row, plain=answer.plain)
    return answer.code


def _cmd_persona_instance_open_chat(args) -> int:
    from agent_runtime.chats import OpenChatAsk, open_persona_chat

    return _print(args, open_persona_chat(OpenChatAsk(
        persona_id=args.persona_id,
        persona_instance_id=getattr(args, "persona_instance_id", None),
        session_id=getattr(args, "session_id", None),
        new_session=bool(getattr(args, "new_session", False)),
        idempotency_key=getattr(args, "idempotency_key", None),
        requested_by=getattr(args, "requested_by", None),
        correlation_id=getattr(args, "correlation_id", None),
        add_instance=bool(getattr(args, "add_instance", False)),
    )))


def _cmd_persona_chat_delete(args) -> int:
    from agent_runtime.chats import DeleteChatAsk, delete_chat

    return _print(args, delete_chat(DeleteChatAsk(
        session_id=getattr(args, "session_id", None),
        persona_id=getattr(args, "persona_id", None),
        persona_instance_id=getattr(args, "persona_instance_id", None),
        requested_by=getattr(args, "requested_by", None),
    )))
