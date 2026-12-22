"""The typed shapes one Mission Control chat turn moves through in ``persona_runtime``.

``MissionChatTurn`` is the turn's inputs, parsed once where ``mission_chat_reply`` receives them;
``MissionChatLane`` is what setting up the lane resolved for it; ``MissionChatPrompt`` is the two
messages the turn sends. The steps that build and read them live in ``persona_runtime``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.install_roots import PersonaProfileBinding
    from agent_runtime.agents.identity.progress import ChatProgressSink
    from agent_runtime.chat_tools import ChatLaneBundle, TerminalEnvelopeScope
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
    max_wall_seconds: float | None = 120.0
    #: No API-call cap on the chat lane — align with base Hermes, where a conversational turn is
    #: bounded by the tool-calling loop (AgentRunRequest.max_iterations = 90) plus the wall-clock
    #: budget, not a hard call count. Operator chats and agent_chat_send relays share this path; both
    #: keep their wall deadline (max_wall_seconds / the shared relay budget), so a runaway turn is
    #: caught by time + iterations, not an arbitrary 8 that also throttled ordinary multi-step chat.
    max_api_calls: int | None = None
    max_total_tokens: int | None = None
    preloaded_skill_prompt: str | None = None
    workspace_agents_content: str | None = None
    #: The turn context's ONE workdir resolve (D1.12 S1); None makes the lane set-up resolve it.
    workdir: MissionChatWorkdir | None = None
    root_chat_session_id: str | None = None
    turn_account: tuple[str | None] | None = None
    operator_origin: dict[str, str] | None = None
    client_message_id: str | None = None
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
