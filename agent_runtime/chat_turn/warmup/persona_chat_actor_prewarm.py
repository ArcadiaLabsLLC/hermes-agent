"""Build a chat's resident actor BEFORE its first message arrives.

Why this module exists
----------------------
``write_ahead → agent_ready`` is bimodal. On the second and later turns of one
chat root it is 60-600 ms; on the FIRST turn of a chat root — the exact turn an
operator is watching after opening a chat, and the only turn a fresh chat ever
has — it is 3.0-3.6 s, because that is where ``ProfileRunner._execute_agent_run``
constructs the agent: the OpenAI SDK client, the tool-definition build with its
own ``check_fn`` sweep, and ``tool_search`` activation. Live receipts, 2026-08-23
(serve booted with ``persona_chat.hot_sessions_enabled: true``):

* ``17:33:01Z`` — first message after the boot: ``agent_init_cold=true``,
  bootstrap 3,782 ms of which ``agent_construct_ms=3000``, first byte 10.0 s.
* ``17:33:17Z`` — second message, same chat: ``resident_actor_reused=1``,
  ``agent_init_cold=false``, bootstrap 62 ms, first byte 3.4 s.

The registry and the factory that make the second number possible already
exist (``profile_runner.py``'s ``acquire()`` branch). What did not exist was
anything that called them off the turn's critical path. That is this module: the
same construction, run on a background worker, so the first turn of a chat finds
an already-registered resident entry and pays the second number.

The one property everything here serves: BYTE-MATCH
---------------------------------------------------
``PersonaChatRuntimeRegistry.acquire`` reuses an entry only when the caller's
``signature`` and ``revision`` match the stored ones exactly; a mismatch CLOSES
the entry and rebuilds. So a pre-built actor whose signature the next turn does
not reproduce is not merely useless — it is pure cost, and worse than no prewarm
at all. (This is not hypothetical: the 2026-08-23T14:45:14Z live turn recorded
``resident_rebuild_runtime_signature_changed`` because the signature folded
persona-instance row liveness. That defect is fixed; this module must not
reintroduce its shape.)

Three rules follow, and they explain every awkward-looking import below:

1. **The signature is COMPUTED by the turn's own code, never re-derived.**
   :func:`agent_runtime.chat_turn.engine.mission_chat_actor_reuse_key.mission_chat_runtime_signature`
   is the single authority, called here with the same arguments
   ``build_mission_chat_turn_context`` passes it. This module's job is to
   reproduce the INPUTS, and it reproduces each of them through the turn's own
   resolver as well: ``_persona_by_id`` for the persona,
   ``apply_instance_model_overrides`` for the instance tier,
   ``next_turn_model_selection`` for the model (the cascade and the dispatch-lineage tiers),
   ``chat_session_model_config`` for the chat-scoped override,
   ``load_agent_runtime_config`` for the config, ``chat_lane_bundle`` (through
   the signature's own resolvers) for the tool contract and permission state.
2. **The revision and the active session id are read from the SAME places.**
   ``persona_chat_native_revision`` and ``persona_chat_native_tip``, the
   helpers the send path calls, on a SessionDB opened exactly as the send path
   opens it. A revision mismatch is a rebuild, not a re-prepare.
3. **The construction runs under the real scope stack.** Not a hand-rolled
   context: ``ProfileAgentRunner.prewarm`` runs ``_execute_agent_run`` with
   ``prewarm_only=True``, so the agent is built inside ``WORKDIR_LOCK``,
   ``persona_profile_context`` (the profile ``.env``), the workdir,
   tool-execution / chat-root / terminal-envelope / skill scopes, and this
   persona's MCP admission — and torn down the same way. An agent constructed
   under different scopes would be a different agent.

What it will not do
-------------------
**It never guesses a turn input it cannot know.** One input is genuinely
unknowable here: ``--agents-file``, the operator's workspace ``AGENTS.md``,
which the launcher attaches per turn from a selection it holds client-side. This
module prewarms with no workspace file (the state of every chat that has none).
For a WORKSPACE-BOUND chat the first turn's signature therefore differs and
``acquire`` rebuilds — that turn pays exactly what it pays today, and the
prewarmed actor is discarded. That is the honest cost, stated rather than
papered over with a guessed path; the alternative (fabricating a workspace
pointer) would ground a real agent's terminal at a directory the operator never
chose.

**It sends nothing to a model.** Construction builds an OpenAI client object —
``OpenAI client created (agent_init, shared=True)`` — which is local object
creation over already-resolved credentials; the first byte on the wire is
``codex_stream_request``, which lives in ``run_conversation`` and is on the far
side of this module's early return. So no prompt, no completion, no token spend.

**Two side effects it does inherit from the real path, named rather than
denied.** Both are the first turn's own work, performed earlier:

* ``_resolve_request_runtime`` → ``resolve_runtime_provider`` reads credentials.
  On ``openai-codex`` (this lane's live provider) that is a local ``auth.json``
  read, but the resolver is provider-shaped: a Vertex persona mints a short-lived
  OAuth2 access token, and a Nous credential pool may refresh an expired agent
  key. Those are network calls — the SAME ones the chat's first turn would make,
  and its result is cached for the turn behind it
  (``RUNTIME_RESOLVE_CACHE_TTL_SECONDS``), so the prewarm pays them instead of
  the operator. It is not a new class of call, and it is not sent to a model.
* MCP admission spawns this persona's declared servers and registers their
  tools, exactly as the first turn would have — and tears them down on the way
  out, while the run still holds ``WORKDIR_LOCK``.

**It yields to real work.** ``WORKDIR_LOCK`` serializes every run in the
process, so a construction holding it while an operator message arrives ADDS
~3 s to that turn instead of removing it. The guard is
``turn_activity.chat_turns_admitted()`` OR ``profile_runner.agent_runs_in_flight()``
— read immediately before the scope stack is entered, and again after
``_prepare``: if a turn is admitted or any real run is in flight this item
stands down (``skipped_turn_active``) rather than queueing behind it.

The admitted half is chat-turn-prep Stage 7 (CP-2), and it is the half that
fires. ``agent_runs_in_flight()`` counts from ``ProfileAgentRunner.run()``;
a mission-chat turn is admitted at the handler's anchor and spends its whole
pre-admit assembly before any runner exists. §0.2 measured the consequence:
this prewarm ran ``elapsed_ms=5750`` across the ENTIRE pre-admit span of the
turn the operator was typing — into the same chat root it was warming — and
the run gauge read zero throughout.

h-prewarm-order adds the window before the anchor: a turn the serve has
ACCEPTED (``turn_activity.chat_turns_accepted()``, held from the pool submit to
the anchor) stands a prewarm down too. And a boot item yields to a chat the
operator opened after it started (``preempted_by_open``, requeued behind it).

``turn_activity``'s process-wide count is the sole admission authority, and it
covers the same-root case by construction: when any turn is admitted this
stands down, the same-root prewarm included. That is the NO-OP case, now taken
deliberately instead of raced — the turn would have built this exact actor
itself, and instead finds it. Constructions are serialized one at a time on a
single daemon worker, so at most one is ever in flight. A turn arriving DURING
a construction (h-turn-wait) is no longer bounded by the whole construction: the
run asks ``_stand_down_outcome`` at each phase boundary inside ``WORKDIR_LOCK``
and while MCP admission waits, and unwinds (``persona_chat_actor_prewarm_yielded``)
so the turn takes the lock within one phase step.

Triggers
--------
* **serve boot** — one pass after the ready frame, behind the read-model build
  and the provider warmup on the same thread (see ``serve.py``'s ordering
  doctrine), warming ONE chat: Home's agent's ready chat, else that agent's most
  recent chat (owner 2026-11-24). Every other chat warms on demand.
* **chat open** — ``persona instance open-chat``, the capability the launcher
  fires when an operator opens or creates a chat. Deliberately NOT
  ``PersonaInstanceStore.open_chat``, which the SEND path re-enters on every
  turn: hooking there would fire a background construction against every live
  turn.

Both go through :func:`request_chat_actor_prewarm`, which is a no-op whenever
``persona_chat_runtime_registry()`` is ``None`` or the serve never started the
worker (:func:`start_chat_actor_prewarm`, handed the turn resolvers by the serve
composer) — so a CLI one-shot pays nothing and starts no thread.
"""

from __future__ import annotations

import functools
import logging
import threading
import time
from typing import Any

from agent_runtime.chats import with_chat_session_writer_owner
from agent_runtime.chat_turn.engine.chat_actor_construction_spans import ConstructionSpan
from agent_runtime.chat_turn.warmup.chat_actor_first_turn_request import PrewarmRefused, prepare_first_turn_request
from agent_runtime.chat_turn.warmup.chat_actor_prewarm_outcomes import (
    OUTCOME_ALREADY_RESIDENT,
    OUTCOME_PREEMPTED_BY_OPEN,
    OUTCOME_REGISTRY_OFF,
    OUTCOME_SKIPPED_CONSTRUCT_FAILED,
    OUTCOME_SKIPPED_NO_CHAT_ROOT,
    OUTCOME_SKIPPED_TURN_ACTIVE,
    OUTCOME_WARMED,
)
from agent_runtime.chat_turn.warmup.launcher_link_prewarm import LauncherLinkPreparation, launcher_link_prewarm_scope
from agent_runtime.chat_turn.warmup.prewarm_worker import DEFER, DONE, REQUEUE, PrewarmWorker

__layer__ = "lanes"

logger = logging.getLogger(__name__)


# ── receipts ─────────────────────────────────────────────────────────────────
#
# TIMINGS AND IDS ONLY, in the vocabulary of the emitter list in
# ``docs/agent-runtime-harness/07-observability.md``: how long, about which
# root, and what happened. Never a persona display name, never a resolved
# toolset, never anything the construction read.

#: One INFO line per prewarm the worker finishes, with THAT item's outcome and
#: cost. The per-entry half of the receipt — a pass line with only totals cannot
#: answer "which chat was it that took four seconds", and a prewarm whose whole
#: claim is a race against the operator's first message has to be answerable at
#: that grain.
CHAT_ACTOR_PREWARM_DONE_RECEIPT = (
    "persona_chat_actor_prewarm root=%s outcome=%s elapsed_ms=%d"
)

#: h-turn-wait: a prewarm stood down INSIDE the run lock for a turn; ``phase`` names
#: the boundary (``lock_acquired`` .. ``system_prompt_stashed``), ``reason`` the outcome
#: the worker reports for the item. w1123q-replytimings: and what it spent before it stood
#: down -- ``held_ms`` from the item's start to the stand-down, ``prepare_ms`` the request's
#: assembly (``prepare_first_turn_request``: config, model, lane bundle, workspace), then the run's own phases
#: (``absent`` = not reached), so a turn that waited on this prewarm can say for what.
CHAT_ACTOR_PREWARM_YIELDED_RECEIPT = (
    "persona_chat_actor_prewarm_yielded root=%s phase=%s reason=%s held_ms=%d prepare_ms=%d"
    " runtime_resolve_ms=%s mcp_admission_ms=%s construct_ms=%s"
)


# ── the unit of work ─────────────────────────────────────────────────────────


@with_chat_session_writer_owner
def prewarm_chat_actor(root_session_id: str, *, resolvers: Any, instance: Any = None) -> str:
    """Construct and register one chat root's resident actor. Returns an outcome.

    Synchronous and self-contained: everything from resolving the chat's owner
    to the ``acquire()`` that leaves the actor resident. The return value is one
    of the ``OUTCOME_*`` tokens above — this function reports, it never raises
    for an ordinary refusal, and its one raise-through (a construction fault) is
    caught at the bottom and reported as :data:`OUTCOME_SKIPPED_CONSTRUCT_FAILED`.

    Callable directly (a test, an operator diagnosing a chat that will not
    warm); the worker below is just a queue in front of it. ``resolvers`` is the
    turn's :class:`MissionChatTurnResolvers`, built by the composer above
    chat-turn (it carries the context-file loader and the higher features'
    first-turn warm steps).
    """

    from agent_runtime.chats import persona_chat_runtime_registry

    if persona_chat_runtime_registry() is None:
        return OUTCOME_REGISTRY_OFF
    root = str(root_session_id or "").strip()
    if not root:
        return OUTCOME_SKIPPED_NO_CHAT_ROOT

    # The yield decision, taken BEFORE anything expensive and before the scope
    # stack. See the module docstring: standing down costs a warm actor; queueing
    # behind a live turn costs that turn ~3 s.
    #
    # Stage 7 / CP-2: an ADMITTED turn owns the GIL, not only a RUNNING one.
    # §0.2's chat-open prewarm billed ``elapsed_ms=5750`` across the WHOLE of
    # turn 1's pre-admit span, for the very root the operator was typing into,
    # and this read saw nothing the entire time because ``_counted_agent_run``
    # does not increment until ``ProfileAgentRunner.run()``.
    #
    # ``turn_activity``'s process-wide count is the SOLE admission authority and
    # it already covers the same-root case: when any turn is admitted this
    # stands down, including the prewarm for that turn's own root — which is the
    # no-op the module docstring names (that turn would build this exact actor
    # itself, and instead finds it). No per-root admission map is minted here;
    # the GIL this yields to is process-wide, so the counter that guards it is
    # too.
    stand_down = _stand_down_outcome()
    if stand_down is not None:
        return stand_down

    # Stage 6's span opens PAST the yield and covers everything after it: the
    # §0.2 line this bills (``elapsed_ms=5750``) is the whole of
    # ``prepare_first_turn_request`` + ``prewarm``, and ``prepare_first_turn_request`` is not free — it reads
    # SessionDB, resolves the lane bundle and composes the runtime signature.
    # A stand-down above this point recorded nothing, which is the truth about
    # a refusal that constructed nothing.
    started = time.monotonic()
    with ConstructionSpan():
        try:
            prepared = prepare_first_turn_request(root, instance, resolvers)
        except PrewarmRefused as refusal:
            return refusal.outcome
        except Exception:
            logger.debug(
                "chat-actor prewarm could not assemble a request for %s",
                root,
                exc_info=True,
            )
            return OUTCOME_SKIPPED_CONSTRUCT_FAILED

        request, runner = prepared
        prepare_ms = int((time.monotonic() - started) * 1000)
        # Re-read the gauges: assembling the request above reads SessionDB and
        # resolves the lane bundle, which is where a turn that arrived meanwhile
        # would now be. Cheap insurance against the widest part of the window —
        # and under Stage 7 it is the check that actually fires, because a turn
        # arriving during ``prepare_first_turn_request`` is ADMITTED long before it runs.
        #
        # Refusing here still leaves the preparation span honestly recorded:
        # ``prepare_first_turn_request`` really did run and really did cost something. What this
        # prevents is the CONSTRUCTION — the expensive half — colliding with the
        # turn.
        stand_down = _stand_down_outcome()
        if stand_down is not None:
            return stand_down
        # h-turn-wait: both reads above sit BEFORE the run lock. Live 2026-10-06
        # 20:23:58 a turn on another root was accepted after them and its
        # `agent_ready` waited 18.5 s on `WORKDIR_LOCK` while this prewarm sat in a
        # 20 s MCP admission. The run asks the same gauge at every phase boundary
        # inside the lock (and while admission waits) and unwinds when it answers.
        from agent_runtime.chat_turn.engine.profile_runner.errors import PrewarmYielded

        request.prewarm_yield = _stand_down_outcome
        try:
            timing = runner.prewarm(request)
        except PrewarmYielded as yielded:
            spent = yielded.timing
            logger.info(
                CHAT_ACTOR_PREWARM_YIELDED_RECEIPT, root, yielded.phase, yielded.reason,
                int((time.monotonic() - started) * 1000), prepare_ms,
                spent.get("runtime_resolve_ms", "absent"), spent.get("mcp_admission_ms", "absent"),
                spent.get("agent_construct_ms", "absent"),
            )
            return str(yielded.reason)
        except Exception:
            logger.debug(
                "chat-actor prewarm construction failed for %s", root, exc_info=True
            )
            return OUTCOME_SKIPPED_CONSTRUCT_FAILED
        # h-turn1 A3/A4: what the prewarm moved off the first turn, by key; a
        # key absent is work it did not do (the actor already had a prompt, the
        # provider is loopback or has no httpx client).
        # h-prewarm-order: every phase the run timed, so a silent span between
        # two log lines (5.3 s on 2026-10-06 01:24:59) is named by the receipt.
        logger.info(
            "persona_chat_actor_prewarm_first_turn root=%s runtime_resolve_ms=%s mcp_admission_ms=%s"
            " system_prompt_build_ms=%s connect_ms=%s"
            " construct_ms=%s first_turn_warmup_ms=%s mcp_release_ms=%s",
            root,
            timing.get("runtime_resolve_ms", "absent"),
            timing.get("mcp_admission_ms", "absent"),
            timing.get("prewarm_system_prompt_build_ms", "absent"),
            timing.get("prewarm_connect_ms", "absent"),
            timing.get("agent_construct_ms", "absent"),
            timing.get("prewarm_first_turn_warmup_ms", "absent"),
            timing.get("mcp_release_ms", "absent"),
        )
        return (
            OUTCOME_ALREADY_RESIDENT
            if timing.get("resident_actor_reused")
            else OUTCOME_WARMED
        )


def _stand_down_outcome() -> str | None:
    """Why this item must not construct now, or None. Read at both yield points.

    A turn ACCEPTED on the dispatcher but not yet anchored in its handler counts
    (h-prewarm-order): turn ``5377d205`` was accepted 01:25:04.23 and anchored
    04.909, and a same-root prewarm passed the admitted/running reads at 04.73
    and constructed through that turn's pre-admit. And a BOOT item yields to a
    chat the operator has opened since it started (``_ChatActorPrewarms.open_preempts_boot``).
    """

    from agent_runtime.chat_turn.engine.profile_runner.workdir import agent_runs_in_flight
    from agent_runtime.chat_turn.engine.turn_activity import chat_turns_accepted, chat_turns_admitted

    if chat_turns_accepted() > 0 or chat_turns_admitted() > 0 or agent_runs_in_flight() > 0:
        return OUTCOME_SKIPPED_TURN_ACTIVE
    return OUTCOME_PREEMPTED_BY_OPEN if _ACTORS.open_preempts_boot() else None


# ── the background worker ────────────────────────────────────────────────────
#
# The same single-daemon-worker shape as ``persona_prewarm``, for a stronger
# reason: there the argument was cache thrash, here it is the workdir lock. Two
# workers would be two constructions racing for a lock every real turn also
# needs, which is the contention this module exists to avoid — so the queue is
# not merely serialized by preference, it is serialized by contract.
#
# h-prewarm-order: ORDER, not a second worker. An open goes ahead of every queued
# boot item, and a boot item still before its construction stands down at either
# yield point (``preempted_by_open``) and is requeued behind the open. A boot
# item already constructing finishes: it holds ``WORKDIR_LOCK``, which a second
# worker's construction would wait on anyway.

#: h-prewarm-order: a chat the operator OPENS goes ahead of the boot pass. On
#: 2026-10-06 01:24:53 a boot item (the previously-open chat) held this worker
#: 11.7 s; the opened chat queued FIFO behind it and ran beside its first turn.
PRIORITY_OPEN = 0
PRIORITY_BOOT = 1

#: How long the worker waits for an open's app-function refresh before it
#: prepares anyway (the reply normally lands in one round trip).
LINK_REFRESH_WAIT_SECONDS = 10.0


def _warm_root(root: str, link: LauncherLinkPreparation | None, priority: int, *, resolvers: Any) -> str:
    """The worker's unit: prewarm one root under its opening connection; the outcome's disposition.

    The payload ``link`` is the opening connection and its discovery, not just the
    discovery thread: availability is checked in the worker's construction context.
    A turn-active stand-down parks the item until the turn authority's idle
    boundary (``_resume_after_turn``); a boot item preempted by an open is queued
    again behind it (it built nothing yet); every other outcome finishes the item.
    """

    started = time.monotonic()
    try:
        with launcher_link_prewarm_scope(link, timeout=LINK_REFRESH_WAIT_SECONDS):
            outcome = prewarm_chat_actor(root, resolvers=resolvers)
    except Exception:
        outcome = OUTCOME_SKIPPED_CONSTRUCT_FAILED
        logger.warning(
            "chat-actor prewarm raised for %s after %d ms; the next turn on "
            "that chat pays the cold construction it would have avoided",
            root,
            int(max(0.0, time.monotonic() - started) * 1000),
            exc_info=True,
        )
    logger.info(
        CHAT_ACTOR_PREWARM_DONE_RECEIPT,
        root,
        outcome,
        int(max(0.0, time.monotonic() - started) * 1000),
    )
    if outcome == OUTCOME_SKIPPED_TURN_ACTIVE:
        return DEFER
    if outcome == OUTCOME_PREEMPTED_BY_OPEN:
        return REQUEUE
    return DONE


class _ChatActorPrewarms:
    """This process's chat-actor prewarm worker, keyed by chat root, priority-ordered (open before boot).

    Process scope because the resident-chat registry it fills is (one serve
    process serves one profile). None until the serve composer starts it with
    its turn resolvers; a reset forgets it (its thread ends after the item it is on).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.worker: PrewarmWorker | None = None

    def adopt(self, resolvers: Any) -> PrewarmWorker:
        """The worker, built with ``resolvers`` if there is none yet; not started."""

        with self._lock:
            if self.worker is None:
                self.worker = PrewarmWorker(
                    functools.partial(_warm_root, resolvers=resolvers),
                    name="persona-chat-actor-prewarm",
                    # Closes the race where the last turn exits before an item parks.
                    after_item=_resume_after_turn,
                )
            return self.worker

    def open_preempts_boot(self) -> bool:
        """Is the worker on a boot item while a chat-open item waits?"""

        worker = self.worker
        if worker is None:
            return False
        running = worker.running()
        if running is None or running[1] != PRIORITY_BOOT:
            return False
        return any(priority == PRIORITY_OPEN for priority in worker.pending().values())

    def reset(self) -> None:
        with self._lock:
            worker, self.worker = self.worker, None
        if worker is not None:
            worker.stop()


_ACTORS = _ChatActorPrewarms()

from agent_runtime.vocabulary import register_process_state



def _reset_process_state() -> None:
    """Forget the worker, as a fresh import has it."""

    _ACTORS.reset()


register_process_state(__name__, _reset_process_state, holds=("_ACTORS",))


def _resume_after_turn() -> None:
    """Requeue yielded roots once the turn authority observes an idle boundary."""
    if _stand_down_outcome() == OUTCOME_SKIPPED_TURN_ACTIVE:
        return
    worker = _ACTORS.worker
    if worker is not None:
        worker.resume_idle()


from agent_runtime.chat_turn.engine.turn_activity import register_turn_idle_listener
register_turn_idle_listener(_resume_after_turn)


def start_chat_actor_prewarm(resolvers: Any) -> None:
    """Start the single daemon worker with the composer's turn ``resolvers``. Idempotent.

    The serve composer calls it once it set up the resident-chat registry; until then every
    request is ``registry_off`` (a CLI one-shot never starts it).
    """

    _ACTORS.adopt(resolvers).start()


def request_chat_actor_prewarm(
    root_session_id: str | None, *, launcher_link: Any = None, priority: int = PRIORITY_OPEN
) -> str:
    """Queue a chat root for background prewarm. Returns what it did.

    ``registry_off`` — and no thread, no queue entry — whenever
    ``persona_chat_runtime_registry()`` is ``None``. That is the state of every
    CLI one-shot and of any serve whose root config leaves
    ``persona_chat.hot_sessions_enabled`` off, so every hook in the harness is
    inert by default and this module costs an import. Also ``registry_off`` until the
    serve composer started the worker (:func:`start_chat_actor_prewarm`).

    Idempotent by chat root: a root already queued or in flight is reported as
    ``already_running`` rather than queued twice, so a hook that fires on every
    chat-open gesture cannot grow the queue. An OPEN of a root still queued by
    the boot pass promotes it ahead of the rest (``promoted``).

    ``priority``: the open hooks take the default; the boot pass passes
    :data:`PRIORITY_BOOT`, and a boot item yields to any open queued after it.
    """

    from agent_runtime.chats import persona_chat_runtime_registry

    if persona_chat_runtime_registry() is None:
        return OUTCOME_REGISTRY_OFF
    root = str(root_session_id or "").strip()
    if not root:
        return OUTCOME_SKIPPED_NO_CHAT_ROOT
    worker = _ACTORS.worker
    if worker is None:
        return OUTCOME_REGISTRY_OFF
    link = LauncherLinkPreparation.start(launcher_link) if launcher_link is not None else None
    return worker.request(root, priority=priority, payload=link)


__all__ = [
    "CHAT_ACTOR_PREWARM_DONE_RECEIPT",
    "PRIORITY_BOOT",
    "PRIORITY_OPEN",
    "prewarm_chat_actor",
    "request_chat_actor_prewarm",
    "start_chat_actor_prewarm",
]
