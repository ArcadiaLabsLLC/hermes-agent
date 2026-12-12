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
   ``_session_model_config`` for the chat-scoped override,
   ``load_agent_runtime_config`` for the config, ``chat_lane_bundle`` (through
   the signature's own resolvers) for the tool contract and permission state.
2. **The revision and the active session id are read from the SAME places.**
   ``_persona_chat_native_revision`` and ``_persona_chat_native_tip``, the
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
from typing import Any, NamedTuple

from agent_runtime.chat_session_writer import with_chat_session_writer_owner
from agent_runtime.chat_turn.warmup.launcher_link_prewarm import LauncherLinkPreparation, launcher_link_prewarm_scope
from agent_runtime.chat_turn.warmup.prewarm_worker import DEFER, DONE, REQUEUE, PrewarmWorker

__layer__ = "lanes"

logger = logging.getLogger(__name__)


# ── the construction ledger (chat-turn-prep Stage 6, CP-2's second recorder) ──
#
# ``builds_overlapped`` on a turn record answers "did a snapshot build steal
# time from this turn", and on 2026-09-07 it acquitted or convicted three turns
# by itself. The OTHER thing running in that window has no such receipt: the
# chat-open prewarm for the very root the operator was typing into ran 5,750 ms
# across the whole of turn 1's pre-admit span (plan §0.2) — an LRU eviction
# closing eight OpenAI clients over ~1.1 s, a full ``check_fn`` sweep and a
# ``tool_search`` activation — and the only trace was a log line nobody joins to
# a turn.
#
# So a construction records its span exactly the way
# ``agent_runtime.snapshot_build_ledger`` records a build's: monotonic spans in
# a bounded ring, intersected against the turn's own window, and ``None`` — not
# ``0`` — for a process that has never prewarmed and therefore cannot see the
# lane at all. Stage 7 does not move the eviction this bills; it names it, and
# says a stage for it is written only if this receipt convicts it.
#
# What is NOT a construction: the yields. ``prewarm_chat_actor`` stands down
# before assembling anything when a run is in flight, and a refusal that cost
# nothing must not be counted as a span some turn overlapped.

#: Enough history to cover any turn's window several times over. Bounded so a
#: long-lived serve cannot grow it.
_MAX_CONSTRUCTION_SPANS = 256

class _ConstructionLedger:
    """This process's construction spans: a bounded ring of closed spans and the ones still open.

    Process scope because the GIL a construction holds is process-wide, so every
    turn in the process reads the same ledger.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._spans: list[tuple[float, float]] = []
        #: Has this process ever RUN a construction? Distinct from the ring's length
        #: because the ring evicts; once true it stays true, and it is what separates
        #: "none overlapped" from "not observable here".
        self._constructed_any = False
        #: Starts of constructions still running. Counted as overlaps for the same
        #: reason ``snapshot_build_ledger._open`` is (h-chatperf): a turn reads this at
        #: ``stream_done``, and a construction still in flight then was invisible.
        self._open: dict[int, float] = {}

    def record(self, start: float, end: float) -> None:
        with self._lock:
            self._constructed_any = True
            self._spans.append((start, end))
            if len(self._spans) > _MAX_CONSTRUCTION_SPANS:
                del self._spans[:-_MAX_CONSTRUCTION_SPANS]

    def opened(self, span_id: int, start: float) -> None:
        with self._lock:
            self._constructed_any = True
            self._open[span_id] = start

    def closed(self, span_id: int) -> None:
        with self._lock:
            self._open.pop(span_id, None)

    def overlapping(self, window_start: float, window_end: float) -> int | None:
        with self._lock:
            if not self._constructed_any:
                return None
            spans = list(self._spans)
            open_starts = list(self._open.values())
        closed = sum(
            1
            for span_start, span_end in spans
            if span_end >= window_start and span_start <= window_end
        )
        return closed + sum(1 for span_start in open_starts if span_start <= window_end)

    def reset(self) -> None:
        with self._lock:
            self._spans.clear()
            self._open.clear()
            self._constructed_any = False


_CONSTRUCTIONS = _ConstructionLedger()


def record_construction(*, started: float, ended: float) -> None:
    """Record one construction's monotonic span. Never raises.

    A construction that RAISED is recorded: it occupied the process for that
    span whether or not it left an actor resident, and a turn beside it paid the
    same price. Same rule as ``snapshot_build_ledger.record_build``.
    """

    try:
        start = float(started)
        end = float(ended)
    except (TypeError, ValueError):
        return
    if end < start:
        return
    _CONSTRUCTIONS.record(start, end)


def overlapping_constructions(*, start: float, end: float) -> int | None:
    """How many recorded constructions intersect ``[start, end]``.

    ``None`` when this process has never constructed one — the honest answer for
    a CLI child, or for a serve whose hot-session registry is off. ``0`` when it
    has and none touched this window: that is a measurement, and it is the
    answer that acquits the prewarm for a turn.

    Closed interval on both ends, for the same reason
    ``snapshot_build_ledger.overlapping_builds`` uses one: everything around
    this is millisecond-resolution, so the conservative reading is the right one.
    """

    try:
        window_start = float(start)
        window_end = float(end)
    except (TypeError, ValueError):
        return None
    if window_end < window_start:
        return None
    return _CONSTRUCTIONS.overlapping(window_start, window_end)


def reset_construction_spans_for_tests() -> None:
    """Drop every recorded span AND the observed flag. Tests only."""

    _CONSTRUCTIONS.reset()


class _ConstructionSpan:
    """Times a construction and records it on exit. Never swallows."""

    __slots__ = ("_started",)

    def __enter__(self) -> _ConstructionSpan:
        self._started = time.monotonic()
        _CONSTRUCTIONS.opened(id(self), self._started)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        _CONSTRUCTIONS.closed(id(self))
        try:
            record_construction(started=self._started, ended=time.monotonic())
        except Exception:  # pragma: no cover - an instrument never fails a prewarm
            pass
        return False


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

#: One INFO line per boot pass, emitted when the pass has been QUEUED (not when
#: the last item finishes — the worker owns that, one line each). ``candidates``
#: is what the roster offered, ``queued`` what the cap and the dedupe let
#: through; the difference is the cap doing its job, stated rather than inferred.
CHAT_ACTOR_PREWARM_PASS_RECEIPT = (
    "persona_chat_actor_prewarm pass candidates=%d queued=%d skipped=%d elapsed_ms=%d"
)

#: h-turn-wait: a prewarm stood down INSIDE the run lock for a turn; ``phase`` names
#: the boundary (``lock_acquired`` .. ``system_prompt_stashed``), ``reason`` the outcome
#: the worker reports for the item. w1123q-replytimings: and what it spent before it stood
#: down -- ``held_ms`` from the item's start to the stand-down, ``prepare_ms`` the request's
#: assembly (``_prepare``: config, model, lane bundle, workspace), then the run's own phases
#: (``absent`` = not reached), so a turn that waited on this prewarm can say for what.
CHAT_ACTOR_PREWARM_YIELDED_RECEIPT = (
    "persona_chat_actor_prewarm_yielded root=%s phase=%s reason=%s held_ms=%d prepare_ms=%d"
    " runtime_resolve_ms=%s mcp_admission_ms=%s construct_ms=%s"
)

#: An actor was constructed and is now resident for this chat root.
OUTCOME_WARMED = "warmed"

#: The registry already held an entry for this root under this exact signature
#: and revision — a real turn (or an earlier prewarm) got there first.
#: ``acquire`` returned it and nothing was built. Success, not a miss.
OUTCOME_ALREADY_RESIDENT = "already_resident"

#: ``persona_chat.hot_sessions_enabled`` is off, so there is no registry to put
#: an actor in. Every hook is inert in this state; reported rather than silent
#: so "why did nothing warm" has an answer.
OUTCOME_REGISTRY_OFF = "registry_off"

#: A real agent run was in flight in this process. The prewarm stood down rather
#: than queue behind it on ``WORKDIR_LOCK``. See the module docstring.
OUTCOME_SKIPPED_TURN_ACTIVE = "skipped_turn_active"

#: h-prewarm-order: a BOOT item stood down because the operator opened a chat
#: meanwhile; the worker requeues it behind the open (``_warm_root``).
OUTCOME_PREEMPTED_BY_OPEN = "preempted_by_open"

#: No chat root was named, or no persona instance owns the one that was.
OUTCOME_SKIPPED_NO_CHAT_ROOT = "skipped_no_chat_root"

#: The instance names a persona the roster does not resolve.
OUTCOME_SKIPPED_PERSONA_UNRESOLVED = "skipped_persona_unresolved"

#: The persona binds no usable Hermes profile, or its provider is unhealthy.
#: A real turn refuses for the same reason; there is nothing to warm.
OUTCOME_SKIPPED_PROFILE_UNREADY = "skipped_profile_unready"

#: h-chatperf (2026-10-03): the chat's FIRST turn found this prewarmed actor
#: and threw it away (``resident_signature_diff``). Written after the fact by
#: the registry, the only place that can know; see
#: ``persona_chat_continuity.runtime_registry.PREWARM_DISCARDED_RECEIPT``. Cold
#: turn ``1e4c06ba`` was this: 61 deferred tools prewarmed, 71 at the turn.
OUTCOME_DISCARDED_SIGNATURE_MISMATCH = "discarded_signature_mismatch"

#: Construction itself raised. The next real turn pays the cold cost it would
#: have avoided and reports its own error — never this one.
OUTCOME_SKIPPED_CONSTRUCT_FAILED = "skipped_construct_failed"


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

    from agent_runtime.persona_chat_continuity import persona_chat_runtime_registry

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
    # ``_prepare`` + ``prewarm``, and ``_prepare`` is not free — it reads
    # SessionDB, resolves the lane bundle and composes the runtime signature.
    # A stand-down above this point recorded nothing, which is the truth about
    # a refusal that constructed nothing.
    started = time.monotonic()
    with _ConstructionSpan():
        try:
            prepared = _prepare(root, instance, resolvers)
        except _PrewarmRefused as refusal:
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
        # arriving during ``_prepare`` is ADMITTED long before it runs.
        #
        # Refusing here still leaves the preparation span honestly recorded:
        # ``_prepare`` really did run and really did cost something. What this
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


class _PrewarmRefused(Exception):
    """An ordinary, typed refusal from :func:`_prepare`."""

    def __init__(self, outcome: str):
        super().__init__(outcome)
        self.outcome = outcome


def _prepare(root: str, instance: Any, resolvers: Any) -> tuple[Any, Any]:
    """Assemble the EXACT ``AgentRunRequest`` this chat's first turn would build.

    Every value here is produced by the same authority the send path uses, one
    step per job: the persona as the turn folds it, the model the next reply runs
    on, its workspace, the actor's reuse signature, then the request. A private
    copy of any of those answers is a second answer that would drift from the
    first exactly when it mattered (the drift is silent — it costs a rebuild, not
    an error). The authorities are imported function-local because this module is
    imported at serve boot.
    """

    from agent_runtime.chat_session_scope import resolve_instance_chat_scope
    from agent_runtime.chat_turn.engine.profile_runner.runner import ProfileAgentRunner
    from agent_runtime.persona_chat_durability import persona_session_db_for

    cfg, persona, instance, binding = _persona_as_the_turn_folds_it(root, instance)
    # The root's own head (its instance's), the store its first turn writes.
    session_db = persona_session_db_for(resolve_instance_chat_scope(instance))
    model = _next_reply_model(session_db, root, persona, cfg, instance)
    workspace = _first_turn_workspace(resolvers, persona, instance, chat_session_id=root)  # ONE slot/workdir resolve (C2)
    signature = _actor_signature(root, persona, instance, cfg, session_db, model, workspace, resolvers)
    request = _prewarm_request(root, persona, instance, binding, session_db, model, workspace, signature, resolvers)
    return request, ProfileAgentRunner(session_db=session_db)


def _persona_as_the_turn_folds_it(root: str, instance: Any) -> tuple[Any, Any, Any, Any]:
    """The config, the persona with its instance's model overrides folded in, the stamped instance and the
    profile binding; refused when the chat has no root, the persona is gone or its profile is missing."""

    from agent_runtime.agents import persona_by_id, resolve_persona_profile
    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.vocabulary import apply_instance_model_overrides

    if instance is None:
        instance = _instance_for_root(root)
    if instance is None:
        raise _PrewarmRefused(OUTCOME_SKIPPED_NO_CHAT_ROOT)
    cfg = load_agent_runtime_config()
    persona = persona_by_id(cfg, str(getattr(instance, "persona_id", "") or ""))
    if persona is None:
        raise _PrewarmRefused(OUTCOME_SKIPPED_PERSONA_UNRESOLVED)
    instance = _instance_as_the_send_path_stamps_it(persona, instance, root)
    # The send path folds the instance model-override tier into the persona
    # BEFORE it resolves anything else (persona_commands: `persona =
    # apply_instance_model_overrides(persona, instance)`), and the folded
    # persona is what reaches both the signature and the runtime. Folding it
    # anywhere but here would key the actor on a persona nobody runs.
    persona = apply_instance_model_overrides(persona, instance)
    binding = resolve_persona_profile(persona)
    if binding.readiness == "missing_profile":
        raise _PrewarmRefused(OUTCOME_SKIPPED_PROFILE_UNREADY)
    return cfg, persona, instance, binding


class _NextReplyModel(NamedTuple):
    """The model the chat's next reply runs on: the turn's one folded selection and the provider/model it names."""

    session_model_config: Any
    selection: dict
    provider: Any
    model: str


def _next_reply_model(session_db: Any, root: str, persona: Any, cfg: Any, instance: Any) -> _NextReplyModel:
    """The one answer the turn folds (RT-THE-MODEL-A-CHAT-SHOWS-IS-THE-MODEL-ITS-NEXT-REPLY-RUNS-ON): a
    dispatched thread's inherited model is the one warmed, so its first reply pays no rebuild. Refused when a
    turn on it would refuse before it ran: warming an actor it cannot use is work for nobody."""

    from agent_runtime.persona_chat_session import _session_model_config, next_turn_model_selection
    from agent_runtime.providers import assert_provider_health_for_persona

    selection = next_turn_model_selection(
        session_db=session_db, session_id=root, persona=persona, config=cfg, instance=instance,
    )
    provider = selection.get("effective_provider") or getattr(persona, "provider", None)
    model = selection.get("effective_model") or getattr(persona, "model", None) or ""
    try:
        _assert_provider_health(assert_provider_health_for_persona, persona, provider, model)
    except Exception:
        raise _PrewarmRefused(OUTCOME_SKIPPED_PROFILE_UNREADY)
    return _NextReplyModel(_session_model_config(session_db, root), selection, provider, model)


class _ActorSignature(NamedTuple):
    composite: Any
    components: Any


def _actor_signature(
    root: str, persona: Any, instance: Any, cfg: Any, session_db: Any, model: _NextReplyModel, workspace: Any,
    resolvers: Any,
) -> _ActorSignature:
    """Composed, then folded exactly as the turn folds it: the composite is the
    reuse key, the per-component digests ride along so the first real turn's
    refusal (if any) names the component that moved. Seeding them HERE is
    what makes the prewarm-vs-turn half of that diff answerable at all — an
    entry with no component map can only report that the composite changed."""

    from agent_runtime.chat_turn.engine.mission_chat_actor_reuse_key import (
        mission_chat_runtime_signature_components,
        mission_chat_runtime_signature_from_components,
    )

    components = mission_chat_runtime_signature_components(
        persona=persona,
        instance=instance,
        config=cfg,
        session_id=root,
        session_model_config=model.session_model_config,
        model_selection=model.selection,
        # No ``--agents-file``: see the module docstring's "what it will not do".
        # A chat with no workspace selection matches exactly; a workspace-bound
        # one rebuilds on its first turn and costs what it costs today — and now
        # says so, as ``resident_rebuild_component_workspace_agents``.
        workspace_agents_receipt=workspace.receipt,
        surface_prompt="",
        resolvers=resolvers,
    )
    return _ActorSignature(mission_chat_runtime_signature_from_components(components), components)


def _prewarm_request(
    root: str, persona: Any, instance: Any, binding: Any, session_db: Any, model: _NextReplyModel,
    workspace: Any, signature: _ActorSignature, resolvers: Any,
) -> Any:
    """The first turn's ``AgentRunRequest``, marked prewarm-only."""

    from pathlib import Path

    from agent_runtime.agents import PERSONA_CHAT_SCRATCH_SOURCE, mission_chat_envelope_scope
    from agent_runtime.chat_tools import resolve_chat_lane_bundle as chat_lane_bundle
    from agent_runtime.chat_turn.engine.mission_chat_actor_reuse_key import mission_chat_runtime_signature_digests
    from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest
    from agent_runtime.install_roots import paths
    from agent_runtime.persona_chat_continuity import persona_chat_runtime_registry
    from agent_runtime.persona_chat_session import _persona_chat_native_revision, _persona_chat_native_tip
    from agent_runtime.skills import agent_skill_pointers

    lane_bundle = chat_lane_bundle(persona, session_id=root)
    return AgentRunRequest(
        prewarm_only=True,
        profile=binding.hermes_profile,
        provider=model.provider,
        model=model.model,
        api_mode=model.selection.get("effective_api_mode"),
        reasoning_effort=(model.selection.get("chat_reasoning_effort")
                          or getattr(instance, "reasoning_effort", None)),
        terminal_envelope_scope=mission_chat_envelope_scope(persona, root, lane_bundle),
        mcp_admission=lane_bundle.admission,
        enabled_toolsets=list(lane_bundle.enabled_toolsets),
        blocked_tool_names=list(lane_bundle.blocked_tool_names),
        disabled_toolsets=list(lane_bundle.disabled_toolsets) or None,  # the bundled edition's
        quiet_mode=True,
        skip_context_files=not bool(getattr(persona, "include_core_context_files", False)),
        skip_memory=not bool(getattr(persona, "include_profile_memory", False)),
        platform=PERSONA_CHAT_SCRATCH_SOURCE,
        system_message=_first_turn_system_message(persona, workspace),
        first_turn_warm_steps=resolvers.first_turn_warm_steps,
        skill_surface="mission_chat",
        skill_root_node_mode=False,
        # The agent's skill pointers, bound for the run (``operator_turn_policy``): its list, then its workspace's.
        skills=[str(pointer) for pointer in agent_skill_pointers(
            getattr(persona, "skills", None), getattr(instance, "workspace_id", None))],
        # The tip and the revision the FIRST turn will pass to ``acquire``, read from the same helpers that turn
        # calls; a chat written between this read and that turn rebuilds, which is correct — its history moved.
        session_id=_persona_chat_native_tip(session_db, root),
        **_prompt_surface_kwargs(persona, instance, root, lane_bundle),
        tool_execution_scope_id=root,
        root_chat_session_id=root,
        persona_chat_runtime_registry=persona_chat_runtime_registry(),
        persona_chat_runtime_signature=signature.composite,
        persona_chat_runtime_signature_components=mission_chat_runtime_signature_digests(signature.components),
        persona_chat_native_revision=_persona_chat_native_revision(session_db, root),
        runtime_root=paths.store_root(),
        workdir=Path(workspace.workdir.path) if workspace.workdir.grounded else None,
        # Every callback stays None. A prewarm has no operator watching it, no
        # stream to feed and no turn record to decorate; the resident actor's
        # per-turn handles are (re)bound by
        # ``_prepare_resident_persona_chat_agent`` on the first real turn, which
        # is the seam that exists for exactly this.
    )


def _assert_provider_health(assert_fn: Any, persona: Any, provider: Any, model: Any) -> None:
    """``assert_provider_health_for_persona`` against the EFFECTIVE model tier.

    Mirrors ``mission_chat_reply``: the health check runs on a copy carrying the
    provider/model this run would actually use, never on the roster row's
    declared pair.
    """

    from agent_runtime.vocabulary import AgentPersona

    health_persona = AgentPersona(
        **{
            field: getattr(persona, field)
            for field in getattr(persona, "__dataclass_fields__", {})
        }
    )
    health_persona.provider = provider
    health_persona.model = model
    assert_fn(health_persona)


def _instance_as_the_send_path_stamps_it(persona: Any, instance: Any, root: str) -> Any:
    """*instance* after the store write the send path makes before it signs.

    h-turn1-conn. The send path used to run ``PersonaInstanceStore.ensure_for_personas``
    on every non-auxiliary turn, re-stamping the persona's hidden copy before it signed, and
    the prewarm made the same write first so both signed one row. The send path writes
    nothing before it signs since RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT, so
    the prewarm re-reads the row as it is on disk. Fail-open: the instance as given.
    """

    from agent_runtime.auxiliary_chat import is_auxiliary_chat
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import is_runtime_persona

    instance_id = str(getattr(instance, "id", "") or "")
    if not instance_id or is_auxiliary_chat(instance_id, root) or not is_runtime_persona(persona):
        return instance
    try:
        return PersonaInstanceStore().get(instance_id)
    except Exception:
        logger.debug("prewarm could not re-read instance %s after the send path's stamp", instance_id,
                     exc_info=True)
        return instance


def _instance_for_root(root: str) -> Any:
    """The persona instance whose bound chat root is *root*, else the one its id names.

    The second rung is Home's ready chat (``home_next_chat``): minted UNSELECTED, so no instance
    has it bound, and its prewarm answered ``skipped_no_chat_root`` (read live on the QA serve
    2026-11-23: every first message rebuilt its agent, ``resident_actor_reused=0``). A minted
    chat id names its owner (``persona_chat_<instance>_<12 hex>``)."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import chat_session_owner_instance_id

    try:
        instances = PersonaInstanceStore().list_all()
    except Exception:
        return None
    for instance in instances:
        bound = str(
            getattr(instance, "default_chat_session_id", None)
            or getattr(instance, "session_id", None)
            or ""
        ).strip()
        if bound == root:
            return instance
    owner = chat_session_owner_instance_id(root)
    # MUTATION: return None here and test_an_unselected_ready_chat_is_prewarmed_for_its_owner reddens.
    return next((instance for instance in instances if instance.id == owner), None) if owner else None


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
    """Forget the worker and every construction span, as a fresh import has them."""

    _ACTORS.reset()
    _CONSTRUCTIONS.reset()


register_process_state(__name__, _reset_process_state, holds=("_ACTORS", "_CONSTRUCTIONS"))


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

    from agent_runtime.persona_chat_continuity import persona_chat_runtime_registry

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


# ── the boot pass ────────────────────────────────────────────────────────────


def prewarm_chat_actors_on_boot() -> dict[str, int]:
    """Queue ONE chat at boot: Home's agent's ready chat, else that agent's most recent chat.

    Owner ruling 2026-11-24 (lane w1124e-hotagents, Eternia row
    ``MC-FU-HOMES-READY-CHAT-IS-WARM-ONLY-WHERE-HERMES-KEEPS-CHAT-AGENTS-RESIDENT``):
    "at boot, ready ONLY Home's default agent; load on demand; no preloading beyond that".
    Every other chat warms when it is asked for (chat open, Home's ready-chat ensure, a
    model pick), never at boot. Home's agent is ``readiness_demand.home_agent_persona_id``,
    the one ordering readiness already uses; nothing here names an agent.

    Runs on ``serve``'s existing prewarm thread, AFTER the read-model build and the
    provider warmup (ordering doctrine: ``serve.py``). Gated on ``hot_sessions_enabled``
    and nothing else (see :class:`agent_runtime.store.runtime_config.PersonaChatConfig`).

    Returns the pass's counts (also emitted as :data:`CHAT_ACTOR_PREWARM_PASS_RECEIPT`);
    it never raises, because a warm that did not happen costs latency and never correctness.
    """

    started = time.monotonic()
    counts = {"candidates": 0, "queued": 0, "skipped": 0}
    try:
        from agent_runtime.persona_chat_continuity import persona_chat_runtime_registry

        if persona_chat_runtime_registry() is None:
            return counts
        roots = _boot_candidates()
        counts["candidates"] = len(roots)
        for root in roots:
            if request_chat_actor_prewarm(root, priority=PRIORITY_BOOT) == "started":
                counts["queued"] += 1
            else:
                counts["skipped"] += 1
    except Exception:  # pragma: no cover - a boot must never die on a warmup
        logger.debug("chat-actor boot prewarm pass did not complete", exc_info=True)
        return counts
    logger.info(
        CHAT_ACTOR_PREWARM_PASS_RECEIPT,
        counts["candidates"],
        counts["queued"],
        counts["skipped"],
        int(max(0.0, time.monotonic() - started) * 1000),
    )
    return counts


def _home_agent_id() -> str | None:
    """Home's agent: ``readiness_demand.home_agent_persona_id`` over the runtime personas."""

    from agent_runtime.agents import is_runtime_persona
    from agent_runtime.chat_turn.warmup.readiness_demand import home_agent_persona_id
    from agent_runtime.agents import AgentStore

    return home_agent_persona_id([agent for agent in AgentStore().list_all() if is_runtime_persona(agent)])


def _boot_candidates() -> list[str]:
    """At most ONE root: Home's agent's ready chat, else its most recently active bound chat.

    The ready chat (``home_next_chat``) is the chat Home's next first message lands in, so
    it is the one worth a construction; an install whose Home has not minted one yet warms
    the agent's most recent chat instead (recency is ``updated_at``, the field every
    instance write stamps). No Home agent, or none of its instances bound to a chat, is no
    candidate: this module never mints a chat root.
    """

    try:
        home = _home_agent_id()
    except Exception:
        return []
    if not home:
        return []
    from agent_runtime.home_next_chat import ready_session_ids_for

    try:
        ready = ready_session_ids_for(home)
    except Exception:
        ready = []
    # MUTATION: drop this return and test_the_boot_pass_warms_homes_ready_chat_first reddens.
    if ready:
        return ready[:1]
    from agent_runtime.agents import PersonaInstanceStore

    try:
        instances = list(PersonaInstanceStore().list_all())
    except Exception:
        return []
    dated: list[tuple[str, str]] = []
    for instance in instances:
        # MUTATION: drop this filter and test_the_boot_pass_warms_only_homes_agent reddens.
        if str(getattr(instance, "persona_id", "") or "") != home:
            continue
        root = str(getattr(instance, "default_chat_session_id", None) or "").strip()
        if root:
            dated.append((str(getattr(instance, "updated_at", "") or "").strip(), root))
    # ISO-8601 stamps sort lexicographically; an undated row sorts last, never dropped.
    dated.sort(key=lambda row: row[0], reverse=True)
    return [dated[0][1]] if dated else []


__all__ = [
    "CHAT_ACTOR_PREWARM_DONE_RECEIPT",
    "CHAT_ACTOR_PREWARM_PASS_RECEIPT",
    "OUTCOME_ALREADY_RESIDENT",
    "OUTCOME_PREEMPTED_BY_OPEN",
    "OUTCOME_REGISTRY_OFF",
    "OUTCOME_SKIPPED_CONSTRUCT_FAILED",
    "OUTCOME_SKIPPED_NO_CHAT_ROOT",
    "OUTCOME_SKIPPED_PERSONA_UNRESOLVED",
    "OUTCOME_SKIPPED_PROFILE_UNREADY",
    "OUTCOME_SKIPPED_TURN_ACTIVE",
    "OUTCOME_WARMED",
    "PRIORITY_BOOT",
    "PRIORITY_OPEN",
    "overlapping_constructions",
    "prewarm_chat_actor",
    "prewarm_chat_actors_on_boot",
    "record_construction",
    "request_chat_actor_prewarm",
    "start_chat_actor_prewarm",
    "reset_construction_spans_for_tests",
]


class _FirstTurnWorkspace(NamedTuple):
    """The first turn's workspace facts, from ONE ``_turn_workspace`` resolve."""

    content: str | None
    receipt: dict[str, Any] | None
    workdir: Any


def _first_turn_workspace(
    resolvers: Any, persona: Any, instance: Any, *, chat_session_id: str | None = None
) -> _FirstTurnWorkspace:
    """The turn's own workspace resolve (slot dedup included, D1.12), once per prepare.

    ``content`` is what the turn folds into its system message under an assignment (None
    without one: the launcher's per-turn ``--agents-file`` is never guessed, module
    docstring); ``receipt`` the repo-slot receipt the signature folds (build plan §3.3);
    ``workdir`` the grounding the turn resolves from the same inputs (D1.12 S1) -- the chat's
    own folder (``chat_session_id``, chat-folder rung 4) included, or the prewarmed prompt
    names a cwd the turn does not run in and is discarded as ``runtime_identity_changed``."""

    from agent_runtime.chat_turn.engine.mission_chat_workspace_context import _turn_workspace, workspace_content

    slot_context, _agents, receipt, workdir, category_context = _turn_workspace(
        resolvers, persona, instance, None, chat_session_id=chat_session_id)
    content = workspace_content(slot_context, None, category_context)
    return _FirstTurnWorkspace(content, receipt, workdir)


def _prompt_surface_kwargs(persona: Any, instance: Any, root: str, lane_bundle: Any) -> dict[str, Any]:
    """The prompt-surface inputs the first turn passes, from the turn's own setters (h-prompt S1/S3/S6).

    The deferred tools, the persona's skills index and the instance-scoped prompt
    cache key -- each from the one helper the turn path uses, so the warmed actor's
    request matches the first turn's byte for byte."""

    from agent_runtime.providers import persona_cache_scope_id
    from agent_runtime.chat_tools import chat_lane_index_skills

    return {
        "chat_lane_defer_tools": list(lane_bundle.defer_tools),
        "cache_scope_id": persona_cache_scope_id(getattr(instance, "id", None), root),
        "chat_lane_index_skills": chat_lane_index_skills(persona, lane_bundle.operating_skills),
    }


def _first_turn_system_message(persona: Any, workspace: _FirstTurnWorkspace) -> str:
    """The system message the first turn will pass, through the turn's own builder (h-turn1 A3).

    The prompt the prewarm builds from it is the one that turn adopts, and it adopts
    only on a byte-equal message -- so this is the turn's builder, never a copy."""

    from agent_runtime.agents import mission_chat_surface_message

    return mission_chat_surface_message(persona, "", workspace_agents_content=workspace.content)


