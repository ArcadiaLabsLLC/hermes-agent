"""Opaque client ownership in native session metadata; no account directory."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

__layer__ = "models"


class ConversationOwnerError(ValueError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def client_scope(value: Any) -> str | None:
    """A Launcher digest is a namespace, never a credential or user ID."""
    if value is None:
        return None
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ConversationOwnerError("invalid_client_scope")
    return value


def session_client_scope(row: Mapping[str, Any]) -> str | None:
    if not isinstance(row, Mapping):
        raise ConversationOwnerError("conversation_owner_unreadable")
    config = row.get("model_config") or {}
    try:
        if isinstance(config, str):
            config = json.loads(config)
        if not isinstance(config, Mapping):
            raise ValueError()
        return client_scope(config.get("client_scope"))
    except (ValueError, TypeError) as exc:
        raise ConversationOwnerError("conversation_owner_unreadable") from exc


def require_session_owner(row: Mapping[str, Any], expected: str | None) -> str | None:
    """The chat's recorded owner, or ``conversation_owner_changed`` when another account owns it.

    THE owner rule open, send, history and the directory's ``openable`` share: an unscoped native
    operator call keeps its authority; a scoped client may use a chat its account owns or an untagged
    one (made from the command line), and is refused another account's. Using an untagged chat never
    tags it: the owner returned is the recorded one (``None``), and only a send that MINTS a chat
    stamps it (row ``RT-PKG-A-MESSAGE-SENT-FROM-ETERNIA-INTO-A-CHAT-MADE-FROM-THE-COMMAND-LINE-GOES-THROUGH``,
    owner 2026-12-12)."""

    owner = session_client_scope(row)
    if client_scope(expected) is not None and owner is not None and expected != owner:
        raise ConversationOwnerError("conversation_owner_changed")
    return owner


def request_client_scope(params: Mapping[str, Any]) -> str | None:
    owner = client_scope(params.get("client_scope"))
    if "client_scope" in params and owner is None:
        raise ConversationOwnerError("invalid_client_scope")
    return owner


def checked_client_scope(params: Mapping[str, Any], bound_scope: str | None, *, device: bool,
                         channel: bool = False) -> str | None:
    """THE account a request may act as, or :class:`ConversationOwnerError`.

    The request's own ``client_scope`` is format-checked (:func:`request_client_scope`). A caller that
    holds this install's own credential (``device=False``) acts as the scope it names. A paired
    ``device`` is held to ``bound_scope``, the account its pairing bound, read by the transport's
    caller off the device store and never off the request: naming any other scope is refused
    (``device_account_mismatch``, never a chat's ``conversation_owner_changed``, so a client can tell
    "pair this device again" from "not your chat") and naming none acts as the bound scope. A person's device whose
    pairing bound no account is refused every call (``device_account_unbound``): it never acts as the
    unscoped native operator (owner 2026-12-12, "refused, safe security practice, in practice thats
    not a state that should even occur"). A ``channel`` credential (the owner's own bot gateway,
    narrowed to its bound instances) paired without a scope may name none and stays unscoped, as
    ``RT-EXTERNAL-GATEWAY-CHANNEL-CLIENT-SCOPE`` ruled. Lens seals and every chat verb are answered by
    this one rule (the serve dispatcher hands every device request's checked scope down in its
    ``params``).
    """

    requested = request_client_scope(params)
    if not device:
        return requested
    if bound_scope is None and not channel:
        raise ConversationOwnerError("device_account_unbound")
    if requested is not None and requested != bound_scope:
        raise ConversationOwnerError("device_account_mismatch")
    return bound_scope
