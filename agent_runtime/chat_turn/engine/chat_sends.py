"""The three chat sends as typed values: what a ``runtime.chat.message``, a ``runtime.chat.steer`` and a
``peer.agent_chat.execute`` carry once their params are read.

The chat turn takes one of these, never a params dict: reading and checking the wire params is the transport's
job (``chat_send_params``, which moves up into the serve with ``RT-PKG-RPC-PARAMETER-READERS-MOVE-TO-THE-SERVE``),
and lowering a send to the argv its worker runs is the turn's (``chat_turn``). Every field is already checked:
strings stripped and bounded, flags real booleans, pasted images and files validated but not yet stored, a course
credential parsed and unexpired.

Layer: ``models``. Stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

__layer__ = "models"
__all__ = ["ChatMessageSend", "ChatSend", "ChatSteerSend", "PeerChatSend"]


@dataclass(frozen=True)
class ChatMessageSend:
    """One operator message to an agent (``runtime.chat.message``)."""

    verb: ClassVar[str] = "runtime.chat.message"

    turn_request_id: str
    persona_id: str
    message: str
    #: A first send's ``start`` (``first_send_start.StartRequest``), else None.
    start: Any = None
    session_id: str = ""
    persona_instance_id: str = ""
    title: str = ""
    client_scope: str | None = None
    skills: tuple[str, ...] = ()
    new_session: bool = False
    max_seconds: float | None = None
    provider: str = ""
    model: str = ""
    use_agent_default: bool = False
    clarify_token: str = ""
    surface_prompt: str = ""
    intent_hint: str = ""
    retry_of: str = ""
    turn_provider: str = ""
    turn_model: str = ""
    input_mode: str | None = None
    interrupted: bool = False
    #: Validated pasted parts (``operator_images.OperatorImage`` / ``operator_files.OperatorFile``), stored when the
    #: send is lowered.
    images: tuple[Any, ...] = ()
    files: tuple[Any, ...] = ()
    #: The parsed ``RealmSyncCredential`` a course turn carries as a turn secret, never on the argv.
    course_credential: Any = field(default=None, repr=False, compare=False)
    stream: bool = False
    prepare_spoken_reply: bool = False
    correlation_id: str | None = None


@dataclass(frozen=True)
class ChatSteerSend:
    """A steer into a running turn (``runtime.chat.steer``)."""

    verb: ClassVar[str] = "runtime.chat.steer"

    turn_request_id: str
    session_id: str
    message: str
    persona_id: str = ""
    persona_instance_id: str = ""
    client_scope: str | None = None
    correlation_id: str | None = None


@dataclass(frozen=True)
class PeerChatSend:
    """A paired install's agent asking one of this install's agents (``peer.agent_chat.execute``).

    ``peer_install_id`` is never a param: the RPC handler reads it off the authenticated connection.
    """

    verb: ClassVar[str] = "peer.agent_chat.execute"

    peer_install_id: str
    turn_request_id: str
    target: str
    message: str
    session_id: str = ""
    title: str = ""
    new_session: bool = False
    max_seconds: float | None = None
    clarify_token: str = ""
    correlation_id: str | None = None


ChatSend = ChatMessageSend | ChatSteerSend | PeerChatSend
