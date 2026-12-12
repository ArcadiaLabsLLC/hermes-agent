"""The records an operator chat's gateway turn shares: a build, a turn, one store's gateway transport, one lock.

Holds :data:`OPERATOR_SOURCE` (the ``source`` an operator chat's gateway session carries) and :func:`is_operator`;
the build record (``_Build``) and the build this thread is running (``_building``); the turn record (``_Turn``);
one transport generation of a store's gateway (``_StorePeer``) and the claim of its oldest waiting turn
(``_take_pending``); and ``_lock``, the one lock every operator gateway module takes. The turn as a whole is told in
``operator_gateway_turn``.
"""

from __future__ import annotations

import threading
from collections import deque
from concurrent.futures import Future
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_runtime.conversations.in_process_peer import InProcessPeer

__layer__ = "lanes"
__all__ = ["OPERATOR_SOURCE", "is_operator"]

#: The ``source`` an operator chat's gateway session carries; the seams dispatch on it.
OPERATOR_SOURCE = "eternia_operator"


@dataclass
class _Build:
    execution: Any
    peer: _StorePeer
    agent: Any = None
    #: What the construction raised: the gateway answers a failed build with a bare 5000.
    error: BaseException | None = None


@dataclass
class _Turn:
    execution: Any
    text: str
    done: threading.Event = field(default_factory=threading.Event)
    #: Set when the gateway has finished the turn, its goal judge included (its ``session.info``).
    settled: threading.Event = field(default_factory=threading.Event)
    #: Set when the operator lane has settled the turn (:func:`release_turn`): the gateway's goal judge
    #: waits for it, so a judge always reads a settled turn and the chat lists what is checking.
    released: threading.Event = field(default_factory=threading.Event)
    outcome: tuple | None = None
    error: BaseException | None = None
    agent: Any = None
    home: Path | None = None
    #: The chat's goal as the turn found it: the judge ran on this turn when it moved.
    goal_before: tuple | None = None


_building: ContextVar[_Build | None] = ContextVar("operator_gateway_build", default=None)

_lock = threading.Lock()


@dataclass(eq=False)
class _StorePeer:
    """One transport generation. Its callbacks can only consume this generation's turns."""

    home: Path
    opened: Future[InProcessPeer] = field(default_factory=Future)
    pending: dict[str, deque[_Turn]] = field(default_factory=dict)
    settling: dict[str, _Turn] = field(default_factory=dict)
    closed: bool = False

    @property
    def transport(self) -> InProcessPeer:
        return self.opened.result()


def is_operator(session: dict | None) -> bool:
    return (session or {}).get("source") == OPERATOR_SOURCE


def _take_pending(peer: _StorePeer, sid: str) -> _Turn | None:
    """Claim the oldest turn for this transport and session, once, for its door or a refusal."""
    with _lock:
        queue = peer.pending.get(sid)
        if not queue:
            return None
        turn = queue.popleft()
        if not queue:
            peer.pending.pop(sid, None)
        return turn
