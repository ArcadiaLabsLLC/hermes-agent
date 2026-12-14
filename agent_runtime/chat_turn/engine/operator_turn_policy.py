"""The operator chat's turn policy, run by the serve's one turn engine (``tui_gateway``).

Row ``RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT`` (owner 2026-11-21: "Yes, fold and
delete"); plan ``docs/agent-runtime-harness/planned/operator-chat-on-the-gateway-engine-2026-11-21.md``.
A Mission Control chat turn is the engine's turn: ``prompt.submit`` on the chat's in-process gateway
session (``agent_runtime.chat_turn.engine.operator_gateway_turn``). What the operator lane decides about that turn is this
module's :class:`OperatorTurn`, called from the engine's two fork seams:

* agent build — the gateway's ``agent_factory._make_agent`` asks ``worker_app_functions.operator_agent``,
  which builds through :meth:`OperatorTurn.construct_agent` and :func:`build_agent` (the one builder of an
  operator chat's agent);
* the turn — the gateway's turn thread calls the session agent's ``run_conversation``, whose door runs
  :meth:`OperatorTurn.converse` around the real call (the persona's profile scope must be the innermost
  one, inside the gateway's own profile binding, which ``worker_app_functions.bind_app_function_turn`` runs before).

One object per turn: it holds the turn's state and runs the phases in order; each phase's work lives in
the module for its job. :meth:`acquire` opens or reuses the chat's gateway session before the submit;
:meth:`converse` runs on the engine's turn thread; :meth:`prewarm` opens the session before a chat's first
message. The phases are the old ``AgentRunExecution``'s, in the same order:
``operator_turn_scopes.scopes`` (the whole-run scope stack, the root lock first) -> :meth:`resolve_runtime`
-> ``operator_turn_bounds`` (the wall checkpoint, the MCP admission) -> ``operator_turn_agent`` (the turn's
callbacks, the agent's construction, the chat-root binding) -> ``operator_turn_actor`` (the chat's actor,
built or reused) -> ``operator_turn_conversation`` (the conversation, unbounded or under the wall).
"""

from __future__ import annotations

from contextlib import ExitStack
import time
from typing import Any

import agent_runtime.chat_turn.warmup.idle_turn_keeper as idle_turn_keeper
import agent_runtime.chat_turn.engine.live_turns as live_turns
from agent_runtime.chat_turn.warmup.first_turn_warmup import warm_first_turn_paths
import agent_runtime.chat_turn.engine.operator_turn_runtime as operator_turn_runtime
from agent_runtime.chat_turn.engine.operator_turn_runtime import _FIRST_TURN_STORE_STEPS, _blocked_tool_names_for_run, _notify_agent_ready
from agent_runtime.chat_turn.warmup.prewarmed_system_prompt import refresh_stale_skill_prompt, stash_prewarmed_system_prompt
from agent_runtime.skills import bind_persona_skill_selection, persona_skills_prompt
from agent_runtime.install_roots import PersonaProfileBinding
from agent_runtime.providers import refuse_an_unusable_chosen_credential
from agent_runtime.chat_turn.engine.run_budget import RunBudgetLedger
from agent_runtime.chat_turn.engine.thinking_echo import ReplyEcho
from agent_runtime.vocabulary import positive_float
from agent_runtime.chat_tools import bound_tool_block
from agent_runtime.chat_turn.engine.profile_runner.budget import WallBudgetCheckpoint, _ToolBudgetGuard
from agent_runtime.chat_turn.engine.profile_runner.errors import PrewarmYielded
from agent_runtime.chat_turn.engine.profile_runner.mcp_lane import _steer_mcp_admission_notice
from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest
from agent_runtime.chat_turn.engine.profile_runner.status import _emit_request_timing
from agent_runtime.chat_turn.engine.resident_chat_agent import _finish_resident_persona_chat_agent
from agent_runtime.chat_turn.engine.turn_reasoning import log_turn_effort

from agent_runtime.chat_turn.engine import operator_turn_agent, operator_turn_scopes
from agent_runtime.chat_turn.engine.operator_turn_actor import acquire_session, adopt_actor
from agent_runtime.chat_turn.engine.operator_turn_agent import bind_chat_root, build_turn_state
from agent_runtime.chat_turn.engine.operator_turn_bounds import admit_mcp, arm_wall_checkpoint
from agent_runtime.chat_turn.engine.operator_turn_conversation import converse_under_wall, converse_unbounded

__layer__ = "lanes"

__all__ = ["OperatorTurn"]


# ── one turn, phase by phase ───────────────────────────────────────────────

def prepare_persona_skill_prompt(
    agent: Any, *, system_message: str | None = None, conversation_history: Any = None,
) -> None:
    """Bind this turn's selection once. Only render it when there is a prompt to compare."""
    bind_persona_skill_selection(agent)
    refresh_stale_skill_prompt(
        agent, persona_skills_prompt, system_message=system_message, conversation_history=conversation_history,
    )


class OperatorTurn:
    """One Mission Control chat turn's policy on the engine, in named phases (program rule 17).

    Was ``profile_runner.execute.AgentRunExecution`` (the operator chat's own turn host, which ran the
    conversation itself or, since F1, inside the engine's turn through a second execution). Now one object
    per turn, and the engine runs the turn: :meth:`acquire` gets the chat's gateway session before the
    submit, the engine's agent build calls :meth:`construct_agent`, and the engine's turn thread calls
    :meth:`converse` through the session agent's door (``operator_gateway_turn``).
    """

    def __init__(
        self,
        runner: Any,
        binding: PersonaProfileBinding,
        request: AgentRunRequest,
        *,
        ledger: RunBudgetLedger | None = None,
    ) -> None:
        self.runner = runner
        self.binding = binding
        self.request = request
        self.ledger = ledger if ledger is not None else RunBudgetLedger()
        self.timing: dict[str, Any] = {}
        self.runtime: dict[str, Any] = {}
        self.budget_guard: _ToolBudgetGuard | None = None
        self.wall_checkpoint: WallBudgetCheckpoint | None = None
        self.admission_outcome: Any = None
        self.admitted_servers: tuple = ()
        self.reasoning_kwargs: dict[str, Any] = {}
        self.turn_state: dict[str, Any] = {}
        #: The reply text of the turn's current model response, heard off its stream: a thinking
        #: summary that repeats it is dropped (``thinking_echo``).
        self.reply_echo = ReplyEcho()
        self.agent: Any = None
        self.mcp_scope: ExitStack | None = None
        #: The resident's own pinned writer while ``operator_turn_actor`` builds a resident actor: the actor
        #: outlives this turn's writer, so it is constructed on the pin, never on the turn's handle.
        self.resident_writer: Any = None
        #: Set once the runtime is resolved: the turn's converse reuses the acquisition's answer
        #: (one resolve per turn).
        self._resolved = False
        #: Set when the conversation's wall timers are torn down (``operator_turn_conversation``).
        self._wall_closed = False

    # ── the turn ────────────────────────────────────────────────────────────

    def acquire(self) -> Any:
        """The chat's actor (its gateway session's agent), opened or reused under the turn's scopes,
        without conversing: the caller then submits the turn to that session. The acquisition's
        bounds are its own (a scratch ledger); the turn declares its bounds once, in :meth:`converse`."""

        with operator_turn_scopes.scopes(self, "acquire") as mcp_scope:
            self.mcp_scope = mcp_scope
            refuse_an_unusable_chosen_credential(self.request)
            self.prepare(RunBudgetLedger())
            acquire_session(self)
            _finish_resident_persona_chat_agent(self.agent)
            return self.agent

    def prewarm(self) -> tuple[Any, Any, dict[str, Any]]:
        """Open the chat's gateway session before its first message (no turn runs)."""

        with operator_turn_scopes.scopes(self, "prewarm") as mcp_scope:
            self.mcp_scope = mcp_scope
            self.yield_point("lock_acquired")
            refuse_an_unusable_chosen_credential(self.request)  # review w1118a.69 D1, before any token
            self.prepare(self.ledger, yield_points=True)
            acquire_session(self)
            log_turn_effort(self.request, self.agent, reused=bool(self.timing.get("resident_actor_reused")))
            return self.finish_prewarm()

    def converse(self, agent: Any) -> tuple[Any, Any, dict[str, Any]]:
        """The turn on the chat's actor ``agent``: on the engine's turn thread, inside the door
        (``operator_gateway_turn``), or inline on a turn the engine already runs for this chat."""

        with operator_turn_scopes.scopes(self, "converse") as mcp_scope:
            self.mcp_scope = mcp_scope
            refuse_an_unusable_chosen_credential(self.request)  # review w1118a.69 D1, before any token
            self.prepare(self.ledger)
            adopt_actor(self, agent)
            log_turn_effort(self.request, self.agent, reused=bool(self.timing.get("resident_actor_reused")))
            bind_chat_root(self)
            if self.request.scoped_skill_index:
                prepare_persona_skill_prompt(
                    self.agent, system_message=self.request.system_message,
                    conversation_history=self.request.conversation_history,
                )
            mcp_scope.enter_context(bound_tool_block(
                _blocked_tool_names_for_run(self.request),
                session_ids=(getattr(self.agent, "session_id", None), self.request.session_id),
            ))
            _steer_mcp_admission_notice(self.agent, self.request, self.admission_outcome)
            # RW1-RW3: what this turn is doing, readable by this process's
            # running-work projection and chat heartbeat while it runs.
            mcp_scope.enter_context(live_turns.live_turn(
                turn_id=self.request.turn_id or "",
                session_id=self.request.root_chat_session_id or self.request.session_id or "",
                persona_instance_id=self.request.persona_instance_id or "",
                agent=self.agent,
                request=self.request,  # the card's folder and asker (RT-RUNNING-WORK-ROWS-SAY-WHO-ASKED-…)
            ))
            idle_turn_keeper.note_active_agent(self.agent)  # h-idle-turn: the chat whose socket stays warm
            agent_ready_cleanup = _notify_agent_ready(self.request, self.agent)
            max_wall_seconds = positive_float(self.request.max_wall_seconds)
            if max_wall_seconds is None:
                return converse_unbounded(self, agent_ready_cleanup)
            return converse_under_wall(self, max_wall_seconds, agent_ready_cleanup)

    def prepare(self, ledger: RunBudgetLedger, *, yield_points: bool = False) -> None:
        """The phases before the agent: runtime, wall, MCP admission, the turn's callbacks."""

        self.resolve_runtime()
        arm_wall_checkpoint(self, ledger)
        if yield_points:
            self.yield_point("runtime_resolved")
        admit_mcp(self, ledger)
        if yield_points:
            self.yield_point("mcp_admitted")
        build_turn_state(self)

    def finish_prewarm(self) -> tuple[Any, Any, dict[str, Any]]:
        """A prewarm's tail, with the session's agent built; still under the scopes.

        No turn-scoped attributes, no compression threshold, no MCP steer notice, no ``agent_ready``
        callback and no conversation; the scopes unwind normally on the way out, so the admitted MCP
        scope is torn down while the root lock is still held, exactly as a turn's is.

        ``_finish_resident_persona_chat_agent`` detaches the (already empty) prewarm-local handles, so a
        resident actor is handed to its first real turn in the same state a completed turn leaves it in.
        It runs on the yield path too: the actor is registered by then.

        h-turn1 A3: the first turn's system prompt is built HERE, under the same scopes, and adopted by
        that turn's ``_restore_or_build_system_prompt``. h-conn-pool: then the first turn's one-time
        process costs (spinner catalog, lazy imports, SDK headers), each step a yield point (h-turn-wait).
        """

        try:
            self.yield_point("agent_acquired")
            if self.request.scoped_skill_index:
                bind_persona_skill_selection(self.agent)
            stash_prewarmed_system_prompt(
                self.agent, self.request.system_message, self.timing, render_selection=persona_skills_prompt,
            )
            self.yield_point("system_prompt_stashed")
            warm_first_turn_paths(
                self.agent, self.timing, self.request.first_turn_warm_steps + _FIRST_TURN_STORE_STEPS,
                should_stop=self._prewarm_should_yield)
        finally:
            _finish_resident_persona_chat_agent(self.agent)
        return None, self.agent, self.timing
    def _prewarm_should_yield(self) -> Any:
        """The request's ``prewarm_yield`` answer on a prewarm, else ``None``. Never raises."""

        request = self.request
        if not request.prewarm_only or request.prewarm_yield is None:
            return None
        try:
            return request.prewarm_yield()
        except Exception:  # pragma: no cover - a gauge read never fails a prewarm
            return None

    def yield_point(self, phase: str) -> None:
        """h-turn-wait: a prewarm holding its root lock stands down for a turn.

        Raises :class:`PrewarmYielded`; the scope stack unwinds (MCP teardown first)
        and the lock passes to the waiting turn. A no-op on a real run.
        """

        reason = self._prewarm_should_yield()
        if reason:
            raise PrewarmYielded(phase, reason, self.timing)

    # ── phases before the agent exists ──────────────────────────────────────

    def resolve_runtime(self) -> None:
        request, timing = self.request, self.timing
        if self._resolved:
            # One resolve per turn: the turn converses on the runtime its actor was acquired for.
            return
        self._resolved = True
        try:
            runtime_started = time.perf_counter()
            # Read through the module: the memo's one owner, and the seam a test patches.
            self.runtime = operator_turn_runtime._resolve_request_runtime(request, timing)
            timing["runtime_resolve_ms"] = _emit_request_timing(request, "runtime_resolve", runtime_started)
        except Exception:
            if self.runner._uses_default_agent_factory:
                raise
            self.runtime = {}
            timing["runtime_resolve_ms"] = _emit_request_timing(request, "runtime_resolve", runtime_started, status="failed")

    def construct_agent(self) -> Any:
        """Build the chat's agent for the engine's agent build (``operator_gateway_door.construct``)."""

        return operator_turn_agent.construct_agent(self)

    def open_session(self) -> Any:
        """A new actor: the chat's gateway session, whose agent the engine builds through
        :meth:`construct_agent` (``operator_gateway_session.open_actor``)."""

        from agent_runtime.chat_turn.engine.operator_gateway_session import open_actor

        return open_actor(self)

    # ── phases with the agent ───────────────────────────────────────────────

    # ── the chat's actor: its gateway session ───────────────────────────────

