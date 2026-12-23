"""``ProfileAgentRunner``: what an agent's turn is built and admitted with: an injected agent factory, and the MCP
admission calls the turn policy makes.
"""

from __future__ import annotations

from typing import Any, Callable


from agent_runtime.turn_run.profile_runner.models import AgentRunRequest

__layer__ = "lanes"

__all__ = [
    "ProfileAgentRunner",
]




class ProfileAgentRunner:
    def __init__(self, *, agent_factory: Callable[..., Any] | None = None):
        self._uses_default_agent_factory = agent_factory is None
        #: An injected stand-in for upstream's ``AIAgent`` (a test's fake); None builds the real one
        #: (``operator_agent_build.build_agent``).
        self._agent_factory = agent_factory

    def _admit_mcp_servers(
        self,
        request: AgentRunRequest,
        *,
        stopped: Callable[[], Any] | None = None,
        tell: Callable[[frozenset[str]], Any] | None = None,
    ):
        """Register this run's admitted MCP servers; return the typed outcome.

        Never raises and never blocks past the admission budget — the outcome is
        typed either way, and an empty ``admitted`` simply means "this run gets
        no MCP tools", which is the state every run is in today.

        """

        admission = request.mcp_admission
        if admission is None or getattr(admission, "is_empty", True):
            return None
        from agent_runtime.chat_turn import answers_another_agent, sent_by_a_person
        from agent_runtime.mcp import admit_mcp_servers

        try:
            outcome = admit_mcp_servers(
                admission, watched=sent_by_a_person() and not answers_another_agent(), abandon=stopped, tell=tell)
        except Exception:  # pragma: no cover - admit_mcp_servers already swallows
            return None
        return outcome

    def _release_mcp_admission(
        self,
        servers: tuple[str, ...],
    ) -> None:
        """Release this run's MCP admission; the resident scope stays. Advisory.

        Runs on the way out of ``_execute_agent_run`` for BOTH the completed and
        the raised path, while the run still holds its root lock and is still
        inside ``persona_profile_context``. Since D1.01 (owner ruling 2026-10-10)
        the admitted registry scope lives with its transport session and its
        admission content; isolation between personas is
        ``scope_toolsets_to_admission``, so nothing is deregistered here and the
        registry generation does not move.
        """

        if not servers:
            return
        from agent_runtime.mcp import release_mcp_admission

        try:
            release_mcp_admission(servers)
        except Exception:  # pragma: no cover - release_mcp_admission already swallows
            pass

