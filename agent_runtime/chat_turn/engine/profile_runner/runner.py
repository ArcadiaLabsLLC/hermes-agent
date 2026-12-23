"""``ProfileAgentRunner``: what an agent's turn is built and admitted with: an injected agent factory, a credential
pool and session store, and the MCP admission calls the turn policy makes; and the turn's normalized result.
"""

from __future__ import annotations

from typing import Any, Callable


from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest, AgentRunResult

__layer__ = "lanes"

__all__ = [
    "ProfileAgentRunner",
    "_normalize_result",
]




class ProfileAgentRunner:
    def __init__(self, *, agent_factory: Callable[..., Any] | None = None, credential_pool=None, session_db=None):
        self._uses_default_agent_factory = agent_factory is None
        #: An injected stand-in for upstream's ``AIAgent`` (a test's fake); None builds the real one
        #: (``operator_agent_build.build_agent``).
        self._agent_factory = agent_factory
        self._credential_pool = credential_pool
        self._session_db = session_db

    def _admit_mcp_servers(
        self,
        request: AgentRunRequest,
    ):
        """Register this run's admitted MCP servers; return the typed outcome.

        Never raises and never blocks past the admission budget — the outcome is
        typed either way, and an empty ``admitted`` simply means "this run gets
        no MCP tools", which is the state every run is in today.

        """

        admission = request.mcp_admission
        if admission is None or getattr(admission, "is_empty", True):
            return None
        from agent_runtime.mcp import admit_mcp_servers

        try:
            outcome = admit_mcp_servers(admission)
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


def _normalize_result(result: Any, *, agent) -> AgentRunResult:
    if isinstance(result, dict):
        messages = result.get("messages") if isinstance(result.get("messages"), list) else []
        return AgentRunResult(
            # ``or ""``: an interrupted run returns ``final_response: None``, which ``str``
            # turned into the reply text "None" (RT-STOPPED-TURN-SETTLES-AS-A-REPLY).
            final_response=str(result.get("final_response") or ""),
            session_id=result.get("session_id") or getattr(agent, "session_id", None),
            provider=result.get("provider") or getattr(agent, "provider", None),
            model=result.get("model") or getattr(agent, "model", None),
            base_url=result.get("base_url") or getattr(agent, "base_url", None),
            messages=[msg for msg in messages if isinstance(msg, dict)],
            api_calls=result.get("api_calls"),
            input_tokens=result.get("input_tokens") or result.get("prompt_tokens"),
            output_tokens=result.get("output_tokens") or result.get("completion_tokens"),
            total_tokens=result.get("total_tokens"),
            cache_read_tokens=result.get("cache_read_tokens"),
            cache_write_tokens=result.get("cache_write_tokens"),
            reasoning_tokens=result.get("reasoning_tokens"),
            reasoning_window=dict(result.get("reasoning_window") or {}),
            turn_outcome=result.get("turn_outcome") if isinstance(result.get("turn_outcome"), dict) else None,
            usage_ledger=[
                row for row in (result.get("usage_ledger") or []) if isinstance(row, dict)
            ]
            if isinstance(result.get("usage_ledger"), list)
            else [],
            raw=dict(result),
        )
    return AgentRunResult(
        final_response=str(result),
        session_id=getattr(agent, "session_id", None),
        provider=getattr(agent, "provider", None),
        model=getattr(agent, "model", None),
        base_url=getattr(agent, "base_url", None),
        messages=[],
        raw={"result_type": type(result).__name__},
    )
