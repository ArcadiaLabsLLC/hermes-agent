"""A pending approval rides the ``running_work`` section, raised and settled as stream events.

Row ``RT-FU-A-PENDING-APPROVAL-ARRIVES-AS-AN-UPDATE``. Eternia polled
``runtime.operator.conversation.approvals`` every 2 s for every chat it watched (a running turn,
each running agent request's chat, Home's deck): on the owner's serve 2026-11-23 those reads queued about
1.8 s each behind other reads. The approval is a fact hermes already holds — upstream's gateway
queue (``approval.gate``), which every chat turn of the serve uses
(``session_controls.session_approval_scope``) — so hermes pushes it instead:

* raised: the root's gateway notify callback (``session_controls._notify_root``) calls
  :func:`approval_raised` after upstream queued the entry, which records the root, observes the
  entry's settle (``approval.gate.observe_gateway_settle``, the additive seam) and appends
  :data:`EVENT_APPROVAL_RAISED`;
* settled (answered, denied, timed out, withdrawn, the turn ended): the observer appends
  :data:`EVENT_APPROVAL_SETTLED` after upstream took the entry off the queue.

Both are ``running_work`` events (``stream.frames``): a batch of them ships the section alone,
and inside a turn's batch they name no root, so the turn's overlay (which carries the whole
section) still carries the batch. :func:`pending_approvals` is the section's
``pending_approvals``: each pending request of each root, as ``conversation.approvals``
answers it (``session_controls.pending_session_approvals``, redacted), with its ``session_id``.
``conversation.approvals`` stays as the one-shot read. Each raise and settle also writes
``runtime.operator.conversation.approvals.changed`` into :data:`CHAT_APPROVAL_SUBSCRIPTIONS`, the feed this module
owns and the serve subscribes connections to, keyed by chat root.

Process-local, like :mod:`agent_runtime.chat_turn.engine.live_turns`: only the serve that runs a chat's turns
holds its queue, so a section read in any other process lists none. Every append is fail-safe:
a notice is not the approval, and a raising notify would make upstream deny it for every surface.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import logging
import threading
from typing import Any, Callable, Iterator

from agent_runtime.vocabulary import WorkspaceSubscriptions

__layer__ = "lanes"

__all__ = [
    "APPROVAL_PRESENCE_EVENT_TYPES",
    "CHAT_APPROVALS_CHANGED_METHOD",
    "CHAT_APPROVAL_SUBSCRIPTIONS",
    "EVENT_APPROVAL_RAISED",
    "EVENT_APPROVAL_SETTLED",
    "approval_raised",
    "collect_pending_approvals",
    "pending_approvals",
    "observe_turn_approvals",
]

logger = logging.getLogger(__name__)

#: Registered in :mod:`agent_runtime.vocabulary.event_contracts` in the same commit as this emitter (S55).
EVENT_APPROVAL_RAISED = "running_work.approval_raised"
EVENT_APPROVAL_SETTLED = "running_work.approval_settled"
APPROVAL_PRESENCE_EVENT_TYPES = frozenset({EVENT_APPROVAL_RAISED, EVENT_APPROVAL_SETTLED})

CHAT_APPROVALS_CHANGED_METHOD = "runtime.operator.conversation.approvals.changed"
#: Keyed by chat root: :func:`_publish_change` is its one publisher.
CHAT_APPROVAL_SUBSCRIPTIONS = WorkspaceSubscriptions(CHAT_APPROVALS_CHANGED_METHOD)

_ID_LIMIT = 240

#: Roots that raised an approval in this process and may still hold one. Written by
#: :func:`approval_raised`; a root whose queue is empty leaves it at the next read.
# Each raise replaces the token, even if this root already had a pending request.
_roots: dict[str, object] = {}
_lock = threading.Lock()
ApprovalObserver = Callable[[str, str, bool], None]
_turn_observer: ContextVar[ApprovalObserver | None] = ContextVar("turn_approval_observer", default=None)


@contextmanager
def observe_turn_approvals(observer: ApprovalObserver) -> Iterator[None]:
    """Observe approval IDs from the running turn and their exact settle callbacks."""
    token = _turn_observer.set(observer)
    try:
        yield
    finally:
        _turn_observer.reset(token)


def _publish_change(root: str, request_id: str, pending: bool, observer: ApprovalObserver | None) -> None:
    if observer is not None:
        try:
            observer(root, request_id, pending)
        except Exception:
            logger.debug("approval_presence: turn observer failed", exc_info=True)
    from agent_runtime.chats import ChatActivity, tell_chat_activity

    tell_chat_activity(root, ChatActivity.APPROVALS_CHANGED)
    CHAT_APPROVAL_SUBSCRIPTIONS.publish(root, {"session_id": root})


def approval_raised(session_id: str, data: dict[str, Any]) -> bool:
    """One raised approval of ``session_id``'s queue: observe its settle, append the raise. Never raises."""

    try:
        from agent_runtime.vocabulary import safe_assignment_text

        root = safe_assignment_text(session_id, limit=_ID_LIMIT)
        request_id = safe_assignment_text(data.get("request_id"), limit=_ID_LIMIT)
        if not root:
            return False
        with _lock:
            _roots[root] = object()
        observer = _turn_observer.get()
        if request_id:
            from approval.gate import observe_gateway_settle

            # Keep the raise ahead of its settle, even when another client
            # resolves the request as we install the queue observer.
            order = threading.Lock()

            def settled(reason: Any) -> None:
                with order:
                    _publish_change(root, request_id, False, observer)
                    _append_approval_event(EVENT_APPROVAL_SETTLED, root, request_id, reason)

            with order:
                if observe_gateway_settle(root, request_id, settled):
                    _publish_change(root, request_id, True, observer)
                    return _append_approval_event(EVENT_APPROVAL_RAISED, root, request_id, None)
        # The request may already have settled before it could be observed.
        _publish_change(root, request_id, False, None)
        return False
    except Exception:
        logger.debug("approval_presence: the raise notice failed", exc_info=True)
        return False


def collect_pending_approvals(read: Callable[[str], list[dict] | None]) -> list[dict]:
    """Visit only observed roots. None suppresses a root. Only a proven empty queue may prune it."""
    with _lock:
        observed = sorted(_roots.items())
    rows = []
    for root, generation in observed:
        pending = read(root)
        if pending is None:
            continue
        if not pending:
            with _lock:
                if _roots.get(root) is generation:
                    del _roots[root]
        rows.extend({"session_id": root, **row} for row in pending)
    return rows


def pending_approvals() -> list[dict[str, Any]]:
    """The best-effort frame section. An inventory request uses the strict reader instead."""
    def read(root):
        try:
            from agent_runtime.chats import pending_session_approvals

            return pending_session_approvals(root)
        except Exception:
            return None

    return collect_pending_approvals(read)


def _append_approval_event(event_type: str, root: str, request_id: str | None, reason: Any) -> bool:
    try:
        from hermes_time import now

        from agent_runtime.store import EventLog
        from agent_runtime.vocabulary import Event

        payload = {"root_chat_session_id": root, "approval_id": request_id or None}
        # Each type named at its own append so the S55 emitter walk sees both.
        if event_type == EVENT_APPROVAL_SETTLED:
            payload["reason"] = str(reason or "") or None
            EventLog().append(Event(type="running_work.approval_settled", task_id=None, run_id=None,
                                    persona_id=None, ts=now(), payload=payload, session_id=root))
        else:
            EventLog().append(Event(type="running_work.approval_raised", task_id=None, run_id=None,
                                    persona_id=None, ts=now(), payload=payload, session_id=root))
        return True
    except Exception:
        logger.debug("approval_presence: %s for %s was not appended", event_type, root, exc_info=True)
        return False
