"""Who reads what a chat or a workspace holds, taken from the connection a request came in on."""

from __future__ import annotations

from agent_runtime.serve_methods import RpcContext

__layer__ = "lanes"
__all__ = ["artifact_reader"]


def artifact_reader(params: dict, context: RpcContext | None):
    """Bind sensitive reads to dispatcher identity. Absence of an account is never a grant.

    The reader's three facts: ``operator`` is the connection's alone (this computer's own console or pipe,
    ``is_machine_owner``), whether or not it names an account, and never a paired device's or a computer's;
    ``scope`` is the account it names, so its chats and an account-owned workspace still answer by account; ``own``
    is the proof that this is the namespace's own account (``devices.on_own_account``)."""
    from agent_runtime.devices import on_own_account
    from agent_runtime.serve_methods import is_machine_owner
    from agent_runtime.chats import ConversationOwnerError, request_client_scope
    from agent_runtime.chat_history import ArtifactReader
    from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE

    caller = context.caller if context else None
    if getattr(caller, "kind", None) == CALLER_COMPUTER:
        principal = context.principal
        if principal is None or principal.computer_grant_current is None:
            return ArtifactReader(None, False)
        principal.require_live()
        return ArtifactReader(principal.client_scope, False, principal.own)
    local = is_machine_owner(caller)
    try:
        scope = request_client_scope(params)
    except ConversationOwnerError:
        return ArtifactReader(None, False)
    if not local and getattr(caller, "kind", None) != CALLER_DEVICE:
        return ArtifactReader(None, False)
    # MUTATION: answer ``local and scope is None`` here and test_operator_only_local_writes' signed-in desktop is
    # refused its local chart; ``local or scope is None`` and its device naming no account reads as the operator.
    return ArtifactReader(scope, local, on_own_account(caller, scope))
