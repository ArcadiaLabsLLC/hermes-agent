"""``runtime.prompt_context.chat``: one chat's current prompt context, read with one call.

Eternia's context breakdown (how much of the window each part takes) reads a chat's
latest persisted prompt-context row with this call instead of off the snapshot frame
(owner 2026-12-03: "make sure we are doing rpc too not reading from the big frame").

Params: ``persona_instance_id`` and ``session_id``, both required non-empty strings
(anything else is ``invalid_params``, ``data.field`` naming the key). The answer is the
row ``runtime.prompt_context.show`` answers by ``context_id`` — the chat's newest one,
resolved through the prompt-observability store's latest-pointer index
(``prompt_observability.load_chat_latest_context_row``) — or ``{"found": false,
"persona_instance_id": …, "session_id": …}`` when the chat has none (a chat of another
agent included: the index's lane is the pair). A scoped ``client_scope`` reading another
account's chat is refused ``conversation_owner_changed`` (4090). Tier ``console``, as ``.show``. Read-only,
on the read lane. Imports nothing under ``agent_runtime.snapshot`` (W0-G6).
"""

from __future__ import annotations

import json
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve.rpc.serve_rpc.param_readers import read_text
from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    RpcContext,
    defer_read,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"
__all__ = ["CHAT_PROMPT_CONTEXT_METHOD", "artifact_reader", "chat_owner_refusal_frame", "chat_prompt_context"]

CHAT_PROMPT_CONTEXT_METHOD = "runtime.prompt_context.chat"
_KEYS = ("persona_instance_id", "session_id")
_REPLY_CAP_BYTES = 900 * 1024


def artifact_reader(params: dict, context: RpcContext | None):
    """Bind sensitive reads to dispatcher identity. Absence of an account is never a grant.

    The reader's two facts: ``operator`` is the connection's alone (this computer's own console or pipe,
    ``is_machine_owner``), whether or not it names an account, and never a paired device's or a computer's;
    ``scope`` is the account it names, so its chats and an account-owned workspace still answer by account."""
    from agent_runtime.serve.authorization.callers import is_machine_owner
    from agent_runtime.chats import ArtifactReader, ConversationOwnerError, request_client_scope
    from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE

    caller = context.caller if context else None
    if getattr(caller, "kind", None) == CALLER_COMPUTER:
        principal = context.principal
        if principal is None or principal.computer_grant_current is None:
            return ArtifactReader(None, False)
        principal.require_live()
        return ArtifactReader(principal.client_scope, False)
    local = is_machine_owner(caller)
    try:
        scope = request_client_scope(params)
    except ConversationOwnerError:
        return ArtifactReader(None, False)
    if not local and getattr(caller, "kind", None) != CALLER_DEVICE:
        return ArtifactReader(None, False)
    # MUTATION: answer ``local and scope is None`` here and test_operator_only_local_writes' signed-in desktop is
    # refused its local chart; ``local or scope is None`` and its device naming no account reads as the operator.
    return ArtifactReader(scope, local)


def _refuse(key: str, sentence: str) -> ValueError:
    return ValueError(key)


@method(CHAT_PROMPT_CONTEXT_METHOD, tier=TIER_CONSOLE)
def chat_prompt_context(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The chat's newest prompt-context row, or ``found: false``."""

    try:
        persona_instance_id, session_id = (read_text(params, key, refuse=_refuse, required=True) for key in _KEYS)
    except ValueError as exc:
        return err(rid, ERR_INVALID_PARAMS, "Invalid operation parameters.",
                   {"reason": "invalid_parameters", "field": str(exc)})

    def answer() -> dict:
        from agent_runtime.chats import reserve_chat_read_revision
        from agent_runtime.prompt_observability import capture_answer, load_chat_latest_context_row

        revision = reserve_chat_read_revision()

        # MUTATION: drop this check and test_chat_history_owner's other-account context read answers.
        refused = chat_owner_refusal_frame(rid, params, session_id)
        if refused is not None:
            return refused

        try:
            row = load_chat_latest_context_row(persona_instance_id, session_id)
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(rid, ERR_HANDLER_FAILED, f"{CHAT_PROMPT_CONTEXT_METHOD} failed",
                       {"reason": "handler_failed", "method": CHAT_PROMPT_CONTEXT_METHOD,
                        "error_class": type(exc).__name__})
        if row is not None and not artifact_reader(params, context).admits(row.get("session_id")):
            row = None
        row = capture_answer(row, revision, persona_instance_id=persona_instance_id, session_id=session_id)
        if len(json.dumps(row, ensure_ascii=True)) > _REPLY_CAP_BYTES:  # ``.show``'s cap and refusal
            return err(rid, 4130, "This information is too large to display.", {"reason": "response_too_large"})
        return ok(rid, row)

    return defer_read(rid, CHAT_PROMPT_CONTEXT_METHOD, context, answer)


def chat_owner_refusal_frame(rid: Any, params: dict, session_id: str) -> dict | None:
    """The error frame when the request's ``client_scope`` may not use chat ``session_id``, else ``None``:
    the one owner rule (``persona_chat_history.messages.chat_owner_refusal``) as a reply, 4090
    ``conversation_owner_changed`` for another account's chat. The chat reads and the goal verbs share it."""
    from agent_runtime.chats import ConversationOwnerError, request_client_scope
    from agent_runtime.chats import chat_owner_refusal

    try:
        asker = request_client_scope(params)
    except ConversationOwnerError as exc:
        return err(rid, ERR_INVALID_PARAMS, "Invalid conversation owner.", {"reason": exc.reason})
    row = chat_owner_refusal(session_id, asker)
    if row is None:
        return None
    reason = str(row["error_kind"])
    return err(rid, ERR_CONFLICT if reason == "conversation_owner_changed" else ERR_HANDLER_FAILED,
               row["error"], {"reason": reason})
