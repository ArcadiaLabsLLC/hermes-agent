"""``AgentRunRequest`` and ``AgentRunResult`` — what a run is asked and what it
answers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

__layer__ = "models"

__all__ = [
    "AgentRunRequest",
    "AgentRunResult",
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
    # It is intentionally separate from task_id and native compression tip.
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
    platform: str = "agent_runtime"
    skill_surface: str | None = None
    skill_root_node_mode: bool = False
    quiet_mode: bool = True
    skip_context_files: bool = True
    skip_memory: bool = True
    max_iterations: int = 90
    max_wall_seconds: float | None = None
    max_api_calls: int | None = None
    max_total_tokens: int | None = None
    system_message: str | None = None
    user_message: str = ""
    task_id: str | None = None
    progress_callback: Callable[[dict[str, Any]], None] | None = None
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
    # (agent_runtime.chat_tools.terminal_envelope.TerminalEnvelopeScope). Set ONLY by
    # lanes the envelope grant policy governs — mission-chat today. Left None
    # everywhere else, which is how "no other lane changes" is enforced
    # structurally: with no scope bound, ``envelope_decision`` returns None and
    # the terminal tool keeps its legacy pattern-table behavior byte-for-byte.
    terminal_envelope_scope: Any | None = None


@dataclass(slots=True)
class AgentRunResult:
    final_response: str
    session_id: str | None
    provider: str | None
    model: str | None
    base_url: str | None
    messages: list[dict[str, Any]]
    api_calls: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    # Canonical cache/reasoning buckets. ``input_tokens`` is already the uncached,
    # full-price remainder (canonical usage subtracts these; see
    # agent/usage_pricing.CanonicalUsage). Carrying them here keeps the accounting
    # object complete end-to-end so downstream writers never have to reconstruct
    # a lossy subset — the persona-chat bound-session record and the Launcher
    # cache indicator both read from these.
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    reasoning_tokens: int | None = None
    # Per-call canonical usage rows for this turn (call_index/prompt_tokens/…),
    # in call order. The token fields above are turn-cumulative and answer "what
    # did this turn burn"; row 1 answers "how big was the assembled context",
    # which is the only honest source for Mission Control's context budget.
    # Collected per API call by agent_runtime.chat_turn.record.usage_ledger (bound around run_conversation).
    usage_ledger: list[dict[str, Any]] = field(default_factory=list)
    # The turn's ``reasoning_tokens`` / ``reasoning_ms`` from the stream-gap
    # window (``stream_gap_receipt.TurnReasoning.fields``): ``{}`` when the
    # provider reported no reasoning count. Unlike ``reasoning_tokens`` above it
    # tells "reported zero" from "not reported" -- the Thinking row reads this.
    reasoning_window: dict[str, int] = field(default_factory=dict)
    # What the turn left behind (tests, commits, files), folded by
    # agent_runtime.chat_turn.record.turn_outcome from post_tool_call. None when nothing was folded
    # or the path fires no post_tool_call (Codex app-server): absent stays absent.
    turn_outcome: dict[str, Any] | None = None
    latency_ms: int | None = None
    # Mostly ``_ms`` / ``_count`` integers, plus the one structured entry
    # ``run_budget`` (the accounting block from ``run_budget.RunBudgetLedger``).
    # Live downstream readers copy the dict wholesale; S34 retired the dead
    # run-record accumulator that used to filter it to ``_ms``/``_count`` keys.
    profile_timing: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)
