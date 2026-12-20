"""Sets what one turn handler runs under: its admitted window and stop handle, delivery capability, lease provenance, thread policy.

Separate because these bind the handler's context and normalize its input at the anchor, before the turn
asks whether it may start (``chat_admission``) or runs (``chat_turn_commit``). Every import but the
process-state declaration's is function-local.
"""

from __future__ import annotations

import functools
from collections.abc import Callable

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"
__all__ = [
    "_bind_mission_chat_delivery_capability",
    "_mission_chat_lease_provenance",
    "_normalize_deferred_thread_policy",
    "_within_admitted_turn",
    "bind_delivery_drain",
]


class _DeliveryDrain:
    """Whether this process's delivery drain runs (``dispatch_delivery.drain.delivery_drain_is_live``), bound at
    the process start (``install_harness_globals``) so the turn pipeline names no dispatch module above it.
    Unbound, no drain runs here."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.is_live: Callable[[], bool] | None = None


_DRAIN = _DeliveryDrain()
register_process_state(__name__, _DRAIN.reset, holds=("_DRAIN",))


def bind_delivery_drain(is_live: Callable[[], bool]) -> None:
    """Bind the reader of whether this process's delivery drain runs."""

    _DRAIN.is_live = is_live


def _bind_mission_chat_delivery_capability() -> bool:
    """Answer ``async_delivery_supported()`` HONESTLY for this lane. Returns it.

    ``terminal(notify_on_complete / watch_patterns)`` and
    ``delegate_task(background=true)`` consult that flag before promising to
    deliver a result after the turn ends, and they were being told ``True`` on
    the mission-chat lane for the worst possible reason: nothing had ever bound
    the contextvar, so the default answered for it. Nothing in the serve process
    drained the completion queue at all, which made every one of those promises
    unkeepable — the tool registered a watcher, the turn ended, and the result
    went nowhere.

    Now the answer is bound to ONE fact: ``delivery_drain_is_live()``, bound in by the process start
    (:func:`bind_delivery_drain`).

    * **a turn in a process with a LIVE DRAIN ⇒ True.** The drain is the
      consumer the promise names — it walks the durable dispatch store and
      forges completions back into the sender's thread — and it runs in exactly
      one place, the serve loop. So its liveness already distinguishes a
      serve-hosted turn from everything else; no second serve detector needed.
    * **cold one-shot CLI turn ⇒ False.** No drain was ever started there. The
      process exits when the turn does: ``terminal``'s notifications live only
      in this process's in-memory queue and die with it, so that promise is
      simply false. ``delegate_task``'s completions ARE durable and a later
      serve boot could deliver them — but "your subagent result may reappear in
      some future session" is a worse outcome than the inline/synchronous
      fallback ``False`` selects, which returns the result inside the turn that
      asked for it. Refusing the promise is the honest and the more useful
      answer.

    This used to ALSO require ``persona_chat_runtime_registry() is not None``,
    believing the registry "tells serve from CLI". It does not: the registry
    exists only when ``agent_runtime.persona_chat.hot_sessions_enabled`` is set,
    and that flag is an unrelated resident-agent CACHE policy which defaults to
    False and is off in production. The conjunct therefore answered False on
    every default-config serve — with the drain alive and perfectly able to
    deliver — and ``agent_chat_send(wait=false)`` refused on the exact lane it
    was built for, from the day it shipped (2026-08-09 live incident; see
    ``test_a_serve_with_hot_sessions_disabled_still_delivers``). A capability
    must gate on the consumer's own liveness, never on a proxy owned by a
    different feature.
    """

    from agent_runtime.running_work import declare_async_delivery_channel
    from gateway.session_context import declare_stateless_channel

    can_deliver = _DRAIN.is_live is not None and bool(_DRAIN.is_live())
    if can_deliver:
        declare_async_delivery_channel()
    else:
        declare_stateless_channel()
    return can_deliver


def _mission_chat_lease_provenance(args) -> tuple[str | None, str]:
    """``(owner_id, observer_kind)`` for the message-turn root lease.

    ONE fact answers both fields: the serve frame-protocol request id, read from
    the context serve's ``_run`` bound it in. Non-None means this turn arrived
    as a serve request — so the request id itself becomes the lease
    ``owner_id`` (correlating the lease owner file, and the ``lease_owner``
    block a ``chat_busy`` refusal surfaces, with the exact serve frame that
    holds the root) and the observer is labelled ``serve``. None means a
    one-shot CLI turn: no request to correlate (the lease falls back to its
    ``pid-<n>`` owner), labelled ``cli``.

    History, because this line has now lied twice (2026-08-09 investigation):
    ``observer_kind`` was derived from ``persona_chat_runtime_registry() is not
    None`` — the hot-sessions CACHE flag, default off, so every live serve turn
    was labelled ``cli`` in exactly the forensics a ``chat_busy`` incident
    reaches for — and ``owner_id`` read ``args.serve_request_id``, an attribute
    nothing in the tree has ever set, so every owner file carried the
    ``pid-<n>`` fallback instead of the request id the name promised. Both
    fields now read the one authority: the serve request id.

    That id travels with the turn (``TurnRequest`` on *args*, set by whoever started the turn: the
    serve from its own frames, every other caller as unserved), so the pipeline reads it from its own
    input instead of reaching up into the serve.
    """

    from agent_runtime.chat_turn.engine.turn_request import turn_request_of

    serve_request_id = turn_request_of(args).request_id
    return serve_request_id, ("serve" if serve_request_id is not None else "cli")


def _normalize_deferred_thread_policy(args) -> None:
    """Restore the tri-state ``new_session`` argparse cannot express.

    ``--new-session`` is ``store_true``: present is True, absent is False
    ("continue the target's current default thread"). There is no spelling for
    UNSET — "no opinion, let ``agent_runtime.mission_chat.dispatch_session_policy``
    decide" — which is exactly what the in-process dispatch lane forwards, and
    what a DETACHED dispatch has to reproduce across an argv boundary now that
    its turn runs in a child process. Without it every dispatch would silently
    stop opening its own task thread and pile back into one sticky per-pair
    thread.

    Changing ``--new-session``'s own default to ``None`` would express it too,
    and would also start minting a fresh thread for every bare CLI send that
    omits the flag. So the unset case gets its own explicit flag, normalized
    HERE — once, at the boundary where args are first consumed — leaving the
    policy resolver downstream to see exactly the three states it was written
    for, with no second spelling anywhere behind it.
    """

    if getattr(args, "defer_thread_policy", False):
        args.new_session = None


def _within_admitted_turn(handler):
    """Hold chat-turn-prep CP-2's admitted count for one whole turn handler.

    **Why a decorator and not a ``with`` inside the body.** The rule is
    "incremented at the handler anchor, decremented when the handler exits by
    ANY path", and the handler has more than a dozen refusal returns above the
    lease plus fourteen terminal transitions below it. A ``with`` block would
    re-indent ~700 lines of the most-live code in the harness — a diff whose
    risk is out of all proportion to a counter — and an explicit
    increment/decrement pair would have to be repeated at every one of those
    exits, which is precisely the shape that leaks one and wedges the demote
    lane for the life of the process once Stage 7 reads it.

    The window this opens is the handler's first instruction; the anchor
    (``TurnPhaseMarks()``) is two local imports later, so the counted window and
    the measured window begin at the same instant for every purpose this
    counter has. ``functools.wraps`` keeps the wrapped function reachable, which
    is what the AST/source gates over this handler read.

    Nothing decides on the counter in Stage 6 — see
    ``agent_runtime.chat_turn.engine.turn_activity``.
    """

    @functools.wraps(handler)
    def _admitted(args) -> int:
        # Function-local, like every other import in this file.
        from agent_runtime.chat_turn.engine.live_turns import turn_stop_handle
        from agent_runtime.chat_turn.engine.turn_activity import admitted_turn

        # The turn's id, read when a build receipt names the turns it overlapped
        # (``turn_overlap_watch``): the handler writes a minted id back to ``args``.
        # Every reply's ONE stop handle, whoever started it (RT-STOP-REACHES-EVERY-
        # RUNNING-REPLY-THROUGH-ONE-SEAM): a Stop reaches it from the first line on.
        from agent_runtime.chat_turn.engine.operator_gateway_goal import release_turn

        try:
            with admitted_turn(turn_id=lambda: getattr(args, "client_message_id", None)), turn_stop_handle(args):
                return handler(args)
        finally:
            # The turn engine holds the turn's goal judge until the turn has settled here
            # (``operator_gateway_turn``): every exit of the handler lets it go.
            release_turn(getattr(args, "client_message_id", None))

    return _admitted
