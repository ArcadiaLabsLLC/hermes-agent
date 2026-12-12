"""A mission-chat turn's bookkeeping after its reply: deferred past the chat-root lease, and warned on, never silent.

Holds :class:`MissionChatDeferredFinalization` (the post-lease tail the commit phase packages) and the typed warnings
of a non-clean finalization step (:class:`FinalizationWarningKind`, :class:`FinalizationWarning`).
"""

from __future__ import annotations

import contextvars
import threading
from dataclasses import dataclass, field
from enum import StrEnum

__layer__ = "models"
__all__ = ["FinalizationWarning", "FinalizationWarningKind", "MissionChatDeferredFinalization"]

@dataclass(slots=True)
class MissionChatDeferredFinalization:
    """Best-effort turn bookkeeping that runs AFTER the chat-root lease releases.

    The lease exists to serialise WRITES to one chat root. It was, however, held
    for the entire command — including a tail that writes nothing to that root.
    Live incident 2026-08-09: the reply was durable, mirrored, projected and
    emitted at 06:58:02, and the lease did not release until 06:58:48, because
    the session auto-title in between resolved the auxiliary-provider chain
    (marking two providers unhealthy), lazily pip-installed
    ``provider.anthropic``, and then retried a 401 on a revoked OAuth token. The
    operator's next message landed in that window and was refused ``chat_busy``
    — 46 seconds after the answer he was replying to was already on his screen.

    Nothing in that tail writes turn or transcript state. The rule this object
    encodes: **once the terminal frame is emitted, what is left is decoration,
    and decoration does not get to hold the root.** The commit phase PACKAGES it
    here; ``_cmd_mission_chat_message`` RUNS it once the ``with`` block exits.

    Why a mutable holder rather than a wider return type:
    ``_mission_chat_commit_turn`` returns an exit code from ~15 sites, and
    widening that to a tuple would make any missed site a ``TypeError`` on a LIVE
    turn. Why not a field on ``MissionChatTurnPlan``: that object is frozen on
    purpose (see its docstring) — a plan mutable after the lease was taken is
    exactly the ambiguity the plan/commit split retired. This is a separate,
    deliberately mutable carrier for the one value that flows the other way.

    Failure semantics, stated because the move CHANGES them: a thunk that raises
    can no longer reach the commit phase's crash-tail guard, so it can neither
    corrupt the one-JSON-object stdout contract nor flip the exit code — it is
    swallowed by ``run_once`` instead. In exchange, a deferred failure now
    happens strictly after the turn's exit code is decided, so it can never mark
    the turn. That is the intended direction: the turn was complete, durable and
    reported before the deferred work was ever attempted.
    """

    #: Zero-arg thunk packaged under the lease, invoked after it releases.
    thunk: object | None = None
    _cleanup: object | None = field(default=None, repr=False)
    _lock: object = field(default_factory=threading.Lock, repr=False)

    def defer(self, thunk: object) -> None:
        """Package one post-lease thunk; never silently replace its author."""
        with self._lock:
            if self.thunk is not None:
                raise ValueError("mission-chat deferred finalization is already set")
            self.thunk = thunk

    def attach_cleanup(self, cleanup: object) -> bool:
        """Accept ownership only while work is still pending, before dispatch."""
        with self._lock:
            if self.thunk is None:
                return False
            if self._cleanup is not None:
                raise ValueError("mission-chat deferred cleanup is already set")
            self._cleanup = cleanup
            return True

    def _take(self):
        with self._lock:
            thunk, cleanup = self.thunk, self._cleanup
            self.thunk = self._cleanup = None
        return thunk, cleanup

    @staticmethod
    def _release(cleanup) -> None:
        if cleanup is not None:
            cleanup()

    def cancel(self) -> bool:
        """Discard not-started work and release its owner exactly once."""
        thunk, cleanup = self._take()
        self._release(cleanup)
        return thunk is not None

    def run_once(self) -> bool:
        """Run once, releasing the tail owner even when decoration fails."""
        thunk, cleanup = self._take()
        if thunk is None:
            return False
        try:
            thunk()
            return True
        except Exception:
            return False
        finally:
            self._release(cleanup)

    def run_off_path(self) -> threading.Thread | None:
        """Transfer work and cleanup to a daemon, carrying the caller context.

        Construction/start rejection runs the same best-effort tail inline.
        The original holder no longer owns a running child's writer reference.
        """
        thunk, cleanup = self._take()
        if thunk is None:
            return None
        carried = MissionChatDeferredFinalization(thunk=thunk, _cleanup=cleanup)
        try:
            context = contextvars.copy_context()
            worker = threading.Thread(
                target=context.run,
                args=(carried.run_once,),
                name="chat-turn-deferred",
                daemon=True,
            )
            worker.start()
        except Exception:
            carried.run_once()
            return None
        except BaseException:
            carried.cancel()
            raise
        return worker


class FinalizationWarningKind(StrEnum):
    """Why a turn's POST-REPLY bookkeeping did not complete cleanly.

    The reply is durable by the time any of these can happen, so none of them
    fails the turn — but none of them may be silent either, which is what they
    were: the instance-state commit that returns the agent to ``idle`` and
    repoints its default chat thread sat inside a bare ``except Exception:
    pass``, in three places. A cockpit showing an agent stuck ``busy`` after a
    completed turn had no record anywhere of why.
    """

    #: The instance row could not be returned to idle / repointed at the thread.
    INSTANCE_STATE_COMMIT_FAILED = "instance_state_commit_failed"
    #: A turn-journal transition returned a non-``persisted`` outcome.
    TURN_RECORD_NOT_PERSISTED = "turn_record_not_persisted"
    #: A steer left over after the final tool drain could not be queued as the next turn.
    LEFTOVER_STEER_NOT_QUEUED = "leftover_steer_not_queued"


@dataclass(frozen=True, slots=True)
class FinalizationWarning:
    """One typed, wire-shaped account of a non-clean finalization step."""

    kind: FinalizationWarningKind
    detail: str
    #: Which write/step it happened on, when there is more than one of a kind.
    step: str | None = None

    def as_dict(self) -> dict[str, str]:
        row = {"kind": str(self.kind), "detail": self.detail}
        if self.step:
            row["step"] = self.step
        return row
