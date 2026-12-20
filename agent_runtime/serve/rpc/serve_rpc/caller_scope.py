"""Which account a caller may act as on a request: a paired device is held to the scope its pairing
bound, read off the device store, never off the request.

Below the verb families (``channel``, ``discussion``, ``instance_history``, ``lens``, the console
operations and the dispatcher), so they read one answer without importing each other. A test binds a
device's scope by patching :func:`device_identity` here.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"


def device_identity(device_id: str) -> tuple[str, str | None]:
    """The paired row's name and owning account scope (``RT-EXTERNAL-GATEWAY-CHANNEL-CLIENT-SCOPE``).

    Read from the device store, never the request: the scope a channel's conversations carry is
    what the owner bound at pairing, so a gateway cannot file its chats under another account.
    """

    try:
        from agent_runtime.devices import peer_store_root
        from agent_runtime.devices import lookup_device

        record = lookup_device(peer_store_root(), device_id)
    except Exception:
        record = None
    if record is None:
        return device_id, None
    return record.name, record.client_scope


def caller_client_scope(params: dict, caller: Any) -> str | None:
    """The account ``caller`` may act as for this request (``conversation_owner.checked_client_scope``).

    A paired device is held to the scope its pairing bound, read here off the device store
    (:func:`device_identity`), never off the request (one with none bound is refused); every other caller kind holds this install's
    own credential and acts as the scope it names. Raises ``ConversationOwnerError``."""

    from agent_runtime.chats import checked_client_scope
    from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE

    if getattr(caller, "kind", None) == CALLER_COMPUTER:
        from agent_runtime.chats import current_chat_principal

        principal = current_chat_principal()
        return checked_client_scope(params, principal.client_scope if principal else None, device=True)
    if getattr(caller, "kind", None) != CALLER_DEVICE:
        return checked_client_scope(params, None, device=False)
    return checked_client_scope(params, device_identity(caller.device_id)[1], device=True)
