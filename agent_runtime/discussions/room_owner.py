"""Opaque account scope on the existing room admission record."""
from __future__ import annotations

from agent_runtime.chats import client_scope, ConversationOwnerError
from .run_values import DiscussionError, digest
from .definitions import identifier

__layer__ = "stores"


def room_client_scope(run):
    return run["owner_scope"]


def scoped_room_key(key, owner):
    identifier(key, "idempotency_key")
    try:
        owner = client_scope(owner)
    except ConversationOwnerError as exc:
        raise DiscussionError(exc.reason) from exc
    if not owner:
        raise DiscussionError("scope_denied")
    return "account-v2-" + digest({"owner": owner, "key": key})


def require_room_owner(run, expected, *, account_access=True):
    owner = room_client_scope(run)
    if not account_access:
        raise DiscussionError("console_required")
    # The console tier retains its native all-owner view when no scope is sent.
    if expected is not None and owner != expected:
        raise DiscussionError("run_not_found")
