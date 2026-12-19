"""Who asked for one chat turn: the serve request it runs under and the send's origin, carried by the turn.

A turn needs two facts about the request that started it: its serve request id (the chat-root lease's
owner id and its ``serve``/``cli`` label; whether the deferred tail leaves the answer path) and the
send's origin (who sent it, persisted on a queued send and on the turn's record). Before this module the
turn read both from the serve's context variables, from inside itself: the chat-turn pipeline reaching
up into the serve (L4) and the harness CLI (L5).

Coordinator ruling (row ``RT-PKG-A-CHAT-TURNS-ADMIT-RUN-AND-SETTLE-LIVE-IN-THE-CHAT-TURN-FEATURE``): the
request id and the origin belong to the turn, so they travel as part of its input, on the argument
namespace under :data:`TURN_REQUEST_ARG`, never in a module-level slot a later turn could read. There is
no "unbound means CLI" fallback: every caller says who it is (:func:`turn_request_of` refuses a namespace
that carries none). The serve builds a served request from its own frames; a caller with no serve request
(an L2 door caller on its own thread, a one-shot CLI) passes :meth:`TurnRequest.unserved`.

Layer: ``models`` — stdlib only, so every layer may build and read one.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

__layer__ = "models"
__all__ = ["TURN_REQUEST_ARG", "TurnRequest", "TurnRequestMissing", "turn_request_of", "with_turn_request"]

#: The argument-namespace attribute a turn's :class:`TurnRequest` rides on. Not JSON, so
#: ``chat_root_send_queue.persistable_args`` never persists it onto a queued send.
TURN_REQUEST_ARG = "turn_request"


@dataclass(frozen=True, slots=True)
class TurnRequest:
    """The serve request one turn runs under (``None``: none) and the origin of its send."""

    request_id: str | None
    origin: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "origin", MappingProxyType(dict(self.origin)))

    @classmethod
    def unserved(cls) -> TurnRequest:
        """A turn with no serve request: the origin ``queued_turn_origin.send_origin`` gives then."""

        return cls(None, {"owner": None, "gateway": False})

    @property
    def served(self) -> bool:
        """The turn arrived as a serve request."""

        return self.request_id is not None


class TurnRequestMissing(TypeError):
    """A turn's arguments carry no :class:`TurnRequest`: its caller did not say who it is."""


def turn_request_of(args: Any) -> TurnRequest:
    """The :class:`TurnRequest` *args* carries; :class:`TurnRequestMissing` when it carries none."""

    request = getattr(args, TURN_REQUEST_ARG, None)
    if not isinstance(request, TurnRequest):
        raise TurnRequestMissing(
            f"the turn's arguments carry no {TURN_REQUEST_ARG}: every caller of the chat turn says who it is "
            "(the serve's serve_turn_request(), else TurnRequest.unserved())"
        )
    return request


def with_turn_request(args: Any, request: TurnRequest) -> Any:
    """*args* carrying *request* (set in place, returned for chaining)."""

    if not isinstance(request, TurnRequest):
        raise TypeError(f"{TURN_REQUEST_ARG} must be a TurnRequest, not {type(request).__name__}")
    setattr(args, TURN_REQUEST_ARG, request)
    return args
