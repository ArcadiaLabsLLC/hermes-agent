"""The typed shapes one Mission Control chat turn moves through in ``persona_runtime``.

``MissionChatTurn`` is the turn's inputs, parsed once where ``mission_chat_reply`` receives them;
``MissionChatLane`` is what setting up the lane resolved for it; ``MissionChatPrompt`` is the two
messages the turn sends. The steps that build and read them live in ``persona_runtime``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from agent_runtime.install_roots import PersonaProfileBinding
    from agent_runtime.agents.identity.progress import ChatProgressSink
    from agent_runtime.chat_tools import ChatLaneBundle
    from agent_runtime.tool_guards import TerminalEnvelopeScope
    from agent_runtime.chat_turn import MissionChatClarifyCapture
    from agent_runtime.chat_turn import MissionChatWorkdir
    from agent_runtime.vocabulary import AgentPersona

__layer__ = "lanes"


@dataclass(frozen=True)
class MissionChatTurn:
    """One mission-chat turn's inputs, as the caller handed them to ``mission_chat_reply``."""

    persona: AgentPersona
    message: str
    session_id: str | None = None
    permission_session_id: str | None = None
    turn_id: str | None = None
    persona_instance_id: str | None = None
    provider_override: str | None = None
    model_override: str | None = None
    #: The turn's folded api_mode (the selection's ``effective_api_mode``); None derives it.
    api_mode_override: str | None = None
    reasoning_effort: str | None = None
    surface_prompt: str | None = ""
    #: This message cut off the agent's previous spoken reply (``runtime.chat.message`` ``interrupted``).
    interrupted: bool = False
    max_wall_seconds: float | None = 120.0
    #: No API-call cap on the chat lane — align with base Hermes, where a conversational turn is
    #: bounded by the tool-calling loop (AgentRunRequest.max_iterations = 90) plus the wall-clock
    #: budget, not a hard call count. Operator chats and agent_chat_send relays share this path; both
    #: keep their wall deadline (max_wall_seconds / the shared relay budget), so a runaway turn is
    #: caught by time + iterations, not an arbitrary 8 that also throttled ordinary multi-step chat.
    max_api_calls: int | None = None
    max_total_tokens: int | None = None
    stream_callback: Callable[[str | None], None] | None = None
    pre_trace_callback: Callable[[dict], None] | None = None
    trace_callback: Callable[[dict], None] | None = None
    agent_ready_callback: Callable[[object], Callable[[], None] | None] | None = None
    preloaded_skill_prompt: str | None = None
    workspace_agents_content: str | None = None
    #: Absolute path of the operator-selected workspace ``AGENTS.md`` (the ``--agents-file`` receipt).
    #: Content and PATH are threaded separately on purpose: the content is prompt material, the path
    #: is the workspace POINTER rung of the workdir ladder (G6) — the directory the operator aimed this
    #: turn at. Never read for content.
    workspace_agents_path: str | None = None
    #: Build plan §3.3: workdir rung 2 under an assignment.
    primary_slot_path: str | None = None
    #: The turn context's ONE workdir resolve (D1.12 S1); None makes the lane set-up resolve it.
    workdir: MissionChatWorkdir | None = None
    #: The bound assigned slots: their env for every command (call 8e).
    slot_bindings: tuple = ()
    situational_hud_content: str | None = None
    conversation_history: list[dict] | None = None
    reuse_current_user_message: bool = False
    #: Pasted images (operator_images), admitted for this model.
    user_image_paths: tuple[str, ...] = ()
    #: Relay sender attribution. An ``agent_chat_send`` relay resolves the SENDING agent once at the
    #: CLI chokepoint and hands the typed ``relay_from:<persona>:<instance>`` marker down here; the
    #: runner stamps it on the native user row this turn persists so the target's conversation
    #: attributes the message to the sender instead of the operator. ``None`` on every operator/CLI
    #: send — those rows stay byte-identical.
    relay_sender_marker: str | None = None
    #: Whether a person is reading this turn as it streams (``turn_attendance``): the caller decides
    #: from ``requested_by``; None leaves upstream's session-source rule in charge.
    attended: bool | None = None
    root_chat_session_id: str | None = None
    turn_account: tuple[str | None] | None = None
    operator_origin: dict[str, str] | None = None
    client_message_id: str | None = None
    #: The dispatching agent's chat root (``agent_chat_send``); None for a person's own send.
    requested_by_session: str | None = None
    runtime_registry: object = None
    runtime_signature: str | None = None
    #: Receipt-only companion to ``runtime_signature``: the per-component digest map it was folded
    #: from, so a refused reuse can name the component that moved instead of only the composite.
    #: Never consulted to decide reuse.
    runtime_signature_components: dict[str, str] | None = None
    native_revision: str | None = None
    compression_threshold_tokens_override: int | None = None
    compression_protect_first_n_override: int | None = None
    compression_protect_last_n_override: int | None = None
    #: QA-only limit overrides (``agent_runtime.chat_turn.engine.qa_turn_overrides``), already admitted by the caller;
    #: ``None`` on every real turn.
    qa_turn_overrides: object = None

    @property
    def perm_session_id(self) -> str | None:
        """The chat ROOT the permission record, the trace and the cache scope are keyed on."""
        return self.permission_session_id or self.session_id

    @property
    def chat_root(self) -> str | None:
        """The chat root the turn's tool execution and invocation scope are keyed on."""
        return self.root_chat_session_id or self.perm_session_id


@dataclass(frozen=True)
class MissionChatLane:
    """What setting up the lane resolved for one turn: profile, model, tool scope, workdir and sinks."""

    binding: PersonaProfileBinding
    provider: str
    model: str
    #: The whole chat lane's visibility (permission mode, MCP admission, toolsets, blocked tools),
    #: resolved once by the turn-context builder and read here (:mod:`agent_runtime.chat_tools.chat_lane_bundle`).
    bundle: ChatLaneBundle
    workdir: MissionChatWorkdir
    envelope_scope: TerminalEnvelopeScope
    trace_sink: ChatProgressSink | None
    clarify_capture: MissionChatClarifyCapture


@dataclass(frozen=True)
class MissionChatPrompt:
    """The turn's byte-stable system message and its per-turn user message."""

    system_message: str
    user_message: str
