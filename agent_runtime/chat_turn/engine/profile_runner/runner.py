"""``ProfileAgentRunner``: what an agent's turn is built and admitted with: an injected agent factory, a credential
pool and session store, and the MCP admission calls the turn policy makes; and the turn's normalized result.
"""

from __future__ import annotations

import time
from typing import Any, Callable


from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest, AgentRunResult
from agent_runtime.chat_turn.engine.profile_runner.status import _emit_request_timing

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
        timing: dict[str, Any],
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

        started = time.perf_counter()
        try:
            outcome = admit_mcp_servers(
                admission,
            )
        except Exception:  # pragma: no cover - admit_mcp_servers already swallows
            timing["mcp_admission_ms"] = _emit_request_timing(
                request, "mcp_admission", started, status="failed"
            )
            return None
        timing["mcp_admission_ms"] = _emit_request_timing(request, "mcp_admission", started)
        timing["mcp_admitted_servers"] = len(outcome.admitted)
        # D1.01: 1 when every admitted server's resident scope was reused (no
        # registration, no registry generation move), 0 when any was registered.
        reused = bool(outcome.admitted) and set(outcome.admitted) <= set(outcome.reused)
        if outcome.admitted:
            timing["mcp_admission_reused"] = int(reused)
        # T2 (2026-08-09): WHY this turn's admission cost what it did. The
        # millisecond count alone cannot distinguish "MCP admission is
        # expensive" from "one server had to be started", so the LABEL is
        # recorded per server and as a count, and the label is read off the live
        # transport map, never off the clock. The one measured cold spawn
        # (~3,200 ms, one 60-tool stdio server) is NOT a threshold either way:
        # launcher_qa is a compiled Dart exe that spawns cold in ~100 ms, and
        # reading that as a fast failure sent a whole investigation down the
        # wrong branch (corrected 2026-08-26; see mcp_admission.TRANSPORT_COLD).
        # The honest discriminator is the admitted SET below.
        transport_paths = dict(getattr(outcome, "transport_paths", None) or {})
        if transport_paths:
            from agent_runtime.mcp import TRANSPORT_COLD

            timing["mcp_admission_transport"] = transport_paths
            timing["mcp_admission_cold_servers"] = sum(
                1 for path in transport_paths.values() if path == TRANSPORT_COLD
            )
        if request.progress_callback is not None and (outcome.admitted or outcome.denied):
            try:
                request.progress_callback(
                    {
                        "type": "run.progress",
                        "phase": "mcp_admission",
                        "severity": "info" if outcome.admitted else "warning",
                        "step": "mcp_admission_resolved",
                        "status": "ok" if outcome.admitted else "warning",
                        "summary": (
                            ("MCP admission (reused): " if reused else "MCP admission (registered): ")
                            + (", ".join(outcome.admitted) if outcome.admitted else "nothing admitted")
                        ),
                        "mcp_admission": {
                            "admitted": list(outcome.admitted),
                            "denied": outcome.denial_rows(),
                            "duration_ms": outcome.duration_ms,
                            "transport": transport_paths,
                            "reused": list(outcome.reused),
                        },
                    }
                )
            except Exception:
                pass
        return outcome

    def _release_mcp_admission(
        self,
        request: AgentRunRequest,
        servers: tuple[str, ...],
        timing: dict[str, Any],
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

        started = time.perf_counter()
        try:
            outcome = release_mcp_admission(servers)
        except Exception:  # pragma: no cover - release_mcp_admission already swallows
            timing["mcp_release_ms"] = _emit_request_timing(
                request, "mcp_release", started, status="failed"
            )
            return
        timing["mcp_release_ms"] = _emit_request_timing(
            request, "mcp_release", started, status="ok" if outcome.ok else "warning"
        )
        if outcome.ok or request.progress_callback is None:
            return
        try:
            request.progress_callback(
                {
                    "type": "run.progress",
                    "phase": "mcp_admission",
                    "severity": "warning",
                    "step": "mcp_admission_released",
                    "status": "warning",
                    "summary": "MCP admission release: " + ", ".join(outcome.servers),
                    "mcp_release": {
                        "servers": list(outcome.servers),
                        "failures": outcome.failure_rows(),
                        "duration_ms": outcome.duration_ms,
                    },
                }
            )
        except Exception:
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
