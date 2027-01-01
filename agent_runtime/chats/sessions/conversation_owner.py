"""Opaque client ownership in native session metadata; no account directory."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import json
import re
from typing import Any, Callable, Iterator, Mapping

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, Refusal

__layer__ = "models"


class ConversationOwnerError(Refusal, ValueError):
    wire_codes = {"conversation_owner_unreadable": ERR_HANDLER_FAILED}

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def client_scope(value: Any) -> str | None:
    """An Eternia digest is a namespace, never a credential or user ID."""
    if value is None:
        return None
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ConversationOwnerError("invalid_client_scope")
    return value


# Only the internal change log and subscription filters carry this audience.
# It is deliberately outside the client digest alphabet. The mint records
# lens_monitor_id separately, never as a synthetic account in model_config.
_OPERATOR_ONLY = "operator-only"


def _owner_config_from_row(row: Mapping[str, Any]) -> Mapping[str, Any]:
    if not isinstance(row, Mapping):
        raise ConversationOwnerError("conversation_owner_unreadable")
    config = row.get("model_config") or {}
    try:
        if isinstance(config, str):
            config = json.loads(config)
        if not isinstance(config, Mapping):
            raise ValueError()
        return config
    except (ValueError, TypeError) as exc:
        raise ConversationOwnerError("conversation_owner_unreadable") from exc


def _chat_owner_digest(config: Mapping[str, Any]) -> str | None:
    try:
        return client_scope(config.get("client_scope"))
    except ConversationOwnerError as exc:
        raise ConversationOwnerError("conversation_owner_unreadable") from exc


def recorded_client_scope(row: Mapping[str, Any]) -> str | None:
    """The real digest for a wire projection, without the private change-log audience."""
    return _chat_owner_digest(_owner_config_from_row(row))


#: A row fact (never stored metadata): an independent chat with no owner fact whose root opens with a Lens
#: Episode's marker, set by :func:`agent_runtime.chats.sessions.episode_marks.mark_lens_episodes` on the rows
#: the owner check reads. Such a chat predates chat ownership and reads operator-only (fail closed; owner
#: 2026-12-20). An ordinary untagged chat carries no marker and stays open (owner 2026-12-12).
LENS_EPISODE_MARKED = "lens_episode_marked"

#: A row fact (never stored metadata): a chat made on the session authority that records no agent and no account
#: (``continuation_owner``): its client stopped before stamping it. It reads operator-only, never as untagged.
UNSTAMPED = "owner_unstamped"


def session_client_scope(row: Mapping[str, Any]) -> str | None:
    """The chat audience. Peer roots and unattributed episodes, old marked ones included, stay private to
    scoped clients."""
    config = _owner_config_from_row(row)
    owner = _chat_owner_digest(config)
    if "peer_install_id" in config or ("lens_monitor_id" in config and owner is None):
        return _OPERATOR_ONLY
    if owner is None and (row.get(LENS_EPISODE_MARKED) is True or row.get(UNSTAMPED) is True):
        return _OPERATOR_ONLY
    return owner


def require_episode_owner(row: Mapping[str, Any], monitor_id: str, expected: str | None) -> None:
    """Replays and follow-ups need the original monitor AND its exact owner, even for an operator."""
    config = _owner_config_from_row(row)
    if not monitor_id or config.get("lens_monitor_id") != monitor_id or _chat_owner_digest(config) != expected:
        raise ConversationOwnerError("conversation_owner_changed")


@dataclass(frozen=True, slots=True)
class ChatPrincipal:
    """Authenticated request facts. The worker receives this value separately from its argv. ``operator``: the
    dispatcher found the connection to be this computer's own console or pipe (never a parameter's say)."""

    peer_install_id: str | None = None
    client_scope: str | None = None
    computer_grant_current: Callable[[], bool] | None = None
    #: Asks whether a paired device's or install's own row still stands; None for a caller with none.
    row_current: Callable[[], bool] | None = None
    #: Asks whether a paired caller's account is still signed in to Eternia on this computer; None for one of its own.
    account_current: Callable[[], bool] | None = None
    peer_session_id: str | None = None
    operator: bool = False
    #: Asks whether the caller is proven on this namespace's own account (``devices.on_own_account``), when a reader
    #: is built; None proves nothing.
    proves_own: Callable[[], bool] | None = None
    #: Why this account does not reach an agent's chat that records no account (``chat_history.AgentReach``), by the
    #: agent's id and whether the call changes what the agent may do there; None for a caller that is not asked.
    agent_refusal: Callable[..., str | None] | None = None

    @property
    def own(self) -> bool:
        return self.proves_own is not None and self.proves_own()

    def require_live(self) -> None:
        if self.account_current is not None and not self.account_current():
            raise ConversationOwnerError("account_signed_out")
        if self.computer_grant_current is not None and not self.computer_grant_current():
            raise ConversationOwnerError("device_account_unbound")
        if self.row_current is not None and not self.row_current():
            raise ConversationOwnerError("peer_install_unknown" if self.peer_install_id else "device_account_unbound")


_principal: ContextVar[ChatPrincipal | None] = ContextVar("chat_principal", default=None)


def current_chat_principal() -> ChatPrincipal | None:
    return _principal.get()


@contextmanager
def chat_principal_scope(principal: ChatPrincipal | None) -> Iterator[None]:
    token = _principal.set(principal)
    try:
        yield
    finally:
        _principal.reset(token)


def require_peer_owner(row: Mapping[str, Any], peer_install_id: str) -> None:
    """A peer never adopts a local, account-owned, unreadable or another install's root."""
    config = _owner_config_from_row(row)
    creator = config.get("peer_install_id")
    if (not peer_install_id or not creator or creator != peer_install_id
            or "client_scope" in config or "lens_monitor_id" in config):
        raise ConversationOwnerError("foreign_session")


def require_session_owner(row: Mapping[str, Any], expected: str | None) -> str | None:
    """The chat's recorded owner, or ``conversation_owner_changed`` when another account owns it.

    THE owner rule open, send, history and the directory's ``openable`` share: an unscoped native
    operator call keeps its authority; a scoped client may use a chat its account owns or an untagged
    one (made from the command line), and is refused another account's. Using an untagged chat never
    tags it: the owner returned is the recorded one (``None``), and only a send that MINTS a chat
    stamps it. Operator-only episodes are private even when no account is recorded.
    See row ``RT-PKG-A-MESSAGE-SENT-FROM-ETERNIA-INTO-A-CHAT-MADE-FROM-THE-COMMAND-LINE-GOES-THROUGH``,
    owner 2026-12-12."""

    owner = session_client_scope(row)
    if not owner_admits(owner, expected):
        raise ConversationOwnerError("conversation_owner_changed")
    return owner


def owner_admits(owner: str | None, expected: str | None) -> bool:
    """Whether a chat whose recorded owner is *owner* is open to a caller acting as *expected*: the rule
    :func:`require_session_owner` enforces, for a list that leaves out what it would refuse (an unscoped
    caller sees every chat; a scoped one its own and ordinary untagged chats)."""

    if owner == _OPERATOR_ONLY:
        return client_scope(expected) is None
    return client_scope(expected) is None or client_scope(owner) is None or expected == owner


def request_client_scope(params: Mapping[str, Any]) -> str | None:
    owner = client_scope(params.get("client_scope"))
    if "client_scope" in params and owner is None:
        raise ConversationOwnerError("invalid_client_scope")
    return owner


def checked_client_scope(params: Mapping[str, Any], bound_scope: str | None, *, device: bool) -> str | None:
    """THE account a request may act as, or :class:`ConversationOwnerError`.

    The request's own ``client_scope`` is format-checked (:func:`request_client_scope`). A caller that
    holds this install's own credential (``device=False``) acts as the scope it names. A paired
    ``device`` is held to ``bound_scope``, the account its pairing bound, read by the transport's
    caller off the device store and never off the request: naming any other scope is refused
    (``device_account_mismatch``, never a chat's ``conversation_owner_changed``, so a client can tell
    "pair this device again" from "not your chat") and naming none acts as the bound scope. A device
    whose pairing bound no account, a person's or a ``channel`` credential alike, is refused every call
    (``device_account_unbound``): it never acts as the unscoped native operator (owner 2026-12-12,
    "refused, safe security practice, in practice thats not a state that should even occur"; for
    channels, "for ours we should also require it to go through the accounts namespace or originate
    from it"). Lens seals and every chat verb are answered by
    this one rule (the serve dispatcher hands every device request's checked scope down in its
    ``params``).
    """

    requested = request_client_scope(params)
    if not device:
        return requested
    if bound_scope is None:
        raise ConversationOwnerError("device_account_unbound")
    if requested is not None and requested != bound_scope:
        raise ConversationOwnerError("device_account_mismatch")
    return bound_scope
