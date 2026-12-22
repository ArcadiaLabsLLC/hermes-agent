"""An agent's turn policy: what the fork decides about one turn of a persona's chat, before the model is asked.

``authority_policy`` opens a turn on upstream's session authority with an :class:`OperatorTurn`, enters the scope
stack (``operator_turn_scopes.scopes``), and calls :meth:`OperatorTurn.prepare`: the runtime, the wall checkpoint and
the MCP admission (``operator_turn_bounds``) and the turn's callbacks (``operator_turn_agent``). The conversation itself
runs through ``operator_turn_conversation``, unbounded or under the wall.
"""

from __future__ import annotations

from contextlib import ExitStack
import time
from typing import Any

import agent_runtime.chat_turn.engine.operator_turn_runtime as operator_turn_runtime
from agent_runtime.skills import bind_persona_skill_selection, persona_skills_prompt, skills_index_block
from agent_runtime.install_roots import PersonaProfileBinding
from agent_runtime.chat_turn.engine.run_budget import RunBudgetLedger
from agent_runtime.chat_turn.engine.thinking_echo import ReplyEcho
from agent_runtime.chat_turn.engine.profile_runner.budget import WallBudgetCheckpoint, _ToolBudgetGuard
from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest
from agent_runtime.chat_turn.engine.profile_runner.status import _emit_request_timing

from agent_runtime.chat_turn.engine.operator_turn_agent import build_turn_state
from agent_runtime.chat_turn.engine.operator_turn_bounds import admit_mcp, arm_wall_checkpoint

__layer__ = "lanes"

__all__ = ["OperatorTurn", "prepare_persona_skill_prompt"]


def prepare_persona_skill_prompt(
    agent: Any, *, system_message: str | None = None, conversation_history: Any = None,
) -> None:
    """Bind this turn's skill selection once. A stored prompt that lists other skills is built again."""
    from agent_runtime.chat_turn.engine.surface_prompt_note import prompt_in_force
    from agent_runtime.upstream_doors import agent_session_store

    bind_persona_skill_selection(agent)
    stored = prompt_in_force(agent)
    if not stored or skills_index_block(stored) == skills_index_block(persona_skills_prompt(agent) or ""):
        return
    store = agent_session_store(agent)
    if store is not None:
        store.sessions.request_prompt_refresh(agent.session_id)
    elif getattr(agent, "_cached_system_prompt", None):
        # An agent without a session writer keeps its prompt in memory: rebuilt there by the same routine.
        from agent.prompt_refresh import rebuild_for_refresh

        rebuild_for_refresh(agent, system_message, conversation_history, epoch=0)


class OperatorTurn:
    """One turn's policy, one object per turn."""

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
        self.turn_state: dict[str, Any] = {}
        #: The reply text of the turn's current model response, heard off its stream: a thinking
        #: summary that repeats it is dropped (``thinking_echo``).
        self.reply_echo = ReplyEcho()
        self.agent: Any = None
        self.mcp_scope: ExitStack | None = None
        #: Set when the conversation's wall timers are torn down (``operator_turn_conversation``).
        self._wall_closed = False

    def prepare(self, ledger: RunBudgetLedger) -> None:
        """The phases before the agent: runtime, wall, MCP admission, the turn's callbacks."""

        self.resolve_runtime()
        arm_wall_checkpoint(self, ledger)
        admit_mcp(self)
        build_turn_state(self)

    def resolve_runtime(self) -> None:
        request, timing = self.request, self.timing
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
