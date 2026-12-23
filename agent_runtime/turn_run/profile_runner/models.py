"""``AgentRunRequest``: what a run is asked."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

__layer__ = "models"

__all__ = [
    "AgentRunRequest",
]


@dataclass(slots=True)
class AgentRunRequest:
    profile: str | None
    provider: str | None = None
    model: str | None = None
    enabled_toolsets: list[str] | None = None
    disabled_toolsets: list[str] | None = None
    blocked_tool_names: list[str] | None = None
    #: The chat lane's per-persona defer list (``agent_runtime.chat_tools.chat_lane_defer``): tools
    #: re-assembled off the eager array onto the bridge listing. None/empty on every other lane.
    chat_lane_defer_tools: list[str] | None = None
    skills: list[str] | None = None
    # Persona chats offer the resolved pointers and core, including when skills is empty.
    scoped_skill_index: bool = False
    session_id: str | None = None
    # Codex cache-scope routing hint (header-only), DISTINCT from ``session_id``.
    # The persona-chat lane's ``session_id`` is the chat's native tip, which
    # moves when compression rotates it, and the
    # ChatGPT-Codex backend routes its prompt cache on the ``session_id`` /
    # ``x-client-request-id`` HTTP headers. ``cache_scope_id`` supplies a STABLE
    # per-conversation value for those headers without ever touching transcript
    # or session loading (which stay keyed on ``session_id``). None ⇒ the codex
    # transport falls back to ``session_id`` (worker/mission-run lanes carry a
    # real one, so their behavior is unchanged). See T10c / codex.py header seam.
    cache_scope_id: str | None = None
    # Stable persona-chat root used by terminal/file tool ephemeral state.
    # It is intentionally separate from the native compression tip.
    tool_execution_scope_id: str | None = None
    client_message_id: str | None = None
    turn_id: str | None = None
    persona_instance_id: str | None = None
    root_chat_session_id: str | None = None
    turn_account: tuple[str | None] | None = None
    #: The chat root of the agent that dispatched this turn (``agent_chat_send``), None for a person's
    #: own send. Names the lead whose approval policy governs the turn
    #: (``session_controls.turn_approval_policy``); never a mode, only a chat this install resolves.
    requested_by_session: str | None = None
    skill_surface: str | None = None
    skill_root_node_mode: bool = False
    skip_context_files: bool = True
    skip_memory: bool = True
    max_iterations: int = 90
    max_wall_seconds: float | None = None
    max_api_calls: int | None = None
    max_total_tokens: int | None = None
    system_message: str | None = None
    user_message: str = ""
    # Interactive clarify bridge, upstream's batched contract
    # (``tools.clarify_tool``): ``callback(questions) -> {"answers", "outcome",
    # "notice"?}`` over the normalized question list. On the
    # operator/relay chat lane this is a NON-blocking capture (records the
    # question and ends the turn) rather than the CLI's blocking human prompt;
    # unset on autonomous runs so ``clarify`` stays inert there.
    clarify_callback: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None
    runtime_root: Path | None = None
    workdir: Path | None = None
    # Resolved, side-effect-free MCP admission for this run (agent_runtime.
    # mcp_admission.resolve_mcp_admission). Unset on every lane that declares no
    # MCP servers or runs with the admission flag off — which is all of them
    # until an operator enables it. The RUNNER performs the registration, inside
    # the persona profile context and before agent construction, so the decision
    # (policy) and the side effect (spawn) stay separable and separately tested.
    mcp_admission: Any | None = None
    # Lane/role identity for the terminal safety envelope
    # (agent_runtime.tool_guards.terminal_envelope.TerminalEnvelopeScope). Set ONLY by
    # lanes the envelope grant policy governs — mission-chat today. Left None
    # everywhere else, which is how "no other lane changes" is enforced
    # structurally: with no scope bound, ``envelope_decision`` returns None and
    # the terminal tool keeps its legacy pattern-table behavior byte-for-byte.
    terminal_envelope_scope: Any | None = None

