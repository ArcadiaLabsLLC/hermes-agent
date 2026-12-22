from __future__ import annotations

from contextlib import ExitStack
import logging
from pathlib import Path
from typing import Any, Callable

from agent_runtime.install_roots import roots
from agent_runtime.chat_tools import ChatLaneBundle, resolve_chat_lane_bundle as chat_lane_bundle
from agent_runtime.provider_connections import persona_cache_scope_id
from agent_runtime.skills import agent_skill_pointers
from agent_runtime.mcp import LANE_MISSION_CHAT
from agent_runtime.app_functions import launcher_invocation
from agent_runtime.chat_turn import attended_turn
from agent_runtime.agents.identity.account_name import fill_user
from agent_runtime.vocabulary import PERSONA_CHAT_SCRATCH_SOURCE, AgentPersona, NotFound
from agent_runtime.chat_turn import MissionChatClarifyCapture
from agent_runtime.chat_turn import MISSION_CHAT_WORKSPACE_AGENTS_PREAMBLE, mission_chat_identity_prompt, mission_chat_operative_rules, mission_chat_soul_overlay
from agent_runtime.chat_turn import MissionChatWorkdir, chat_folder_path_for, mission_chat_workdir_for_persona
from agent_runtime.chat_turn import TURN_WORKDIR_KEY
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.providers import assert_provider_health_for_model
from agent_runtime.tool_guards import TerminalEnvelopeScope, terminal_envelope_scope_for_persona
from agent_runtime.chat_turn import AgentRunRequest, AgentRunResult, ProfileAgentRunner
from agent_runtime.agents.identity.progress import ChatProgressSink
from agent_runtime.agents.identity.mission_chat_turn_inputs import MissionChatLane, MissionChatPrompt, MissionChatTurn
from agent_runtime.chat_turn import with_surface_prompt_note
from agent_runtime.chat_turn import with_interruption_note
from agent_runtime.chat_tools import turn_permission_scope

__layer__ = "lanes"

logger = logging.getLogger(__name__)


def _instance_workspace_id(persona_instance_id: str | None) -> str | None:
    """The workspace the instance record sits in, or None (no instance, or none recorded)."""
    if not persona_instance_id:
        return None
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    try:
        return PersonaInstanceStore().get(str(persona_instance_id)).workspace_id
    except Exception:  # an unreadable record binds the persona's pointers alone; it never fails the turn
        return None



def _qa_request_fields(overrides) -> dict:
    """The runner fields a QA turn's admitted overrides set (none on a real turn)."""

    if overrides is None:
        return {}
    fields: dict = {
        "qa_checkpoint_after_seconds": overrides.checkpoint_after_seconds,
        "qa_silence_seconds": overrides.silence_seconds,
    }
    if overrides.max_iterations is not None:
        fields["max_iterations"] = overrides.max_iterations
    return fields

class GPTPersonaRuntime:
    def __init__(
        self,
        *,
        default_provider: str | None = None,
        default_model: str | None = None,
        credential_pool=None,
        session_db=None,
        agent_factory=None,
        agent_runner: ProfileAgentRunner | None = None,
        persist_agent_session: bool = True,
    ):
        self._default_provider = default_provider
        self._default_model = default_model
        runner_session_db = session_db if persist_agent_session else None
        self._runner = agent_runner or ProfileAgentRunner(
            agent_factory=agent_factory,
            credential_pool=credential_pool,
            session_db=runner_session_db,
        )

    def _turn_provider_model(
        self, provider_override: str | None, model_override: str | None, api_mode: str | None,
    ) -> tuple[str, str]:
        """The turn's provider and model, refused before the runner when no model resolves or the
        provider is unhealthy."""

        runtime_provider, runtime_model = turn_provider_model(
            provider_override, model_override, self._default_provider, self._default_model,
        )
        if not runtime_model:
            # An empty model id reached anthropic and came back 404 (RT-NO-MODEL-CHAT-SENDS-AND-404S).
            from agent_runtime.providers import ChatModelUnsetError

            raise ChatModelUnsetError(provider=runtime_provider)
        _assert_turn_provider_health(runtime_provider, runtime_model, api_mode)
        return runtime_provider, runtime_model

    def mission_chat_reply(self, persona: AgentPersona, message: str, **turn_fields) -> AgentRunResult:
        """Run the canonical Mission Control chat path: set up the lane, assemble the prompt, run, settle.

        ``turn_fields`` are :class:`MissionChatTurn`'s fields (each documented there), parsed once here;
        an unknown name is a ``TypeError`` as it always was.

        Unlike the older free-floating helper, this uses the normal Hermes
        profile context stack: SOUL.md, profile memory, skills/context files,
        and the profile's standard chat behavior. Mission Control contributes
        only an optional surface prompt, blank by default.

        ``permission_session_id`` resolves the chat-scoped tool permission
        (e.g. an operator-granted ``unbounded`` mode) independently of the run
        ``session_id``. The Mission Control caller
        (``chat_turn_commit/run.py::_run_model``) passes ``session_id`` = the chat's
        native TIP (``persona_chat_native_tip``: the session the turn's rows are
        appended to, which moves when compression rotates it) and the transcript
        as structured ``conversation_history`` — never text folded into the
        message. ``permission_session_id`` is the chat ROOT, which does not move:
        the permission record, the trace and the cache scope are keyed on it —
        keyed on the tip, an unbounded grant would be silently dropped at the
        first compression and the chat would fall back to the role-default toolset.
        """

        turn = MissionChatTurn(persona=persona, message=message, **turn_fields)
        with turn_permission_scope(persona, turn.perm_session_id or "", by_a_person=True):
            lane = self._set_up_lane(turn)
            result = self._execute(turn, lane, _assemble_prompt(turn))
        return _settle_mission_chat_turn(result, turn, lane)

    def _set_up_lane(self, turn: MissionChatTurn) -> MissionChatLane:
        """The turn's lane: its profile (refused when missing), model, tool scope, workdir and sinks."""

        persona = turn.persona
        binding = resolve_persona_profile(persona)
        if binding.readiness == "missing_profile":
            raise ValueError(binding.summary)
        provider, model = self._turn_provider_model(turn.provider_override, turn.model_override, turn.api_mode_override)
        # Non-blocking clarify bridge for this lane: a clarify call records the
        # question and ends the turn instead of blocking on a human queue the
        # spawn does not have. Read back after the run and threaded to the
        # caller as a structured clarify_request.
        clarify_capture = MissionChatClarifyCapture()
        # ONE resolve of the whole chat lane's visibility (permission mode, MCP admission, enabled
        # toolsets, blocked tool names), the same bundle the turn-context builder already resolved.
        # The admission threaded to the runner is the SAME object the toolset scope was resolved
        # against, so the tools the turn asks for and the servers the runner registers can never
        # disagree, and the terminal envelope (mode-aware since 2026-08-09) reads the same answer.
        # See :mod:`agent_runtime.chat_tools.chat_lane_bundle`.
        bundle = chat_lane_bundle(persona, session_id=turn.perm_session_id)
        return MissionChatLane(
            binding=binding, provider=provider, model=model, bundle=bundle,
            workdir=_turn_workdir(turn),
            # Lane/role identity for the terminal safety envelope, bound for the WHOLE run (see
            # :func:`mission_chat_envelope_scope`). The workdir puts a REAL repo in front of the
            # terminal tool, which is what makes the envelope gate load-bearing (G6).
            envelope_scope=mission_chat_envelope_scope(persona, turn.perm_session_id, bundle),
            trace_sink=_chat_trace_sink(session_id=turn.perm_session_id, persona=persona, turn_id=turn.turn_id,
                                        before_first_trace=turn.pre_trace_callback, on_trace=turn.trace_callback),
            clarify_capture=clarify_capture,
        )

    def _execute(self, turn: MissionChatTurn, lane: MissionChatLane, prompt: MissionChatPrompt) -> AgentRunResult:
        """Run the turn's request under its attendance, slot-env and invocation scopes."""

        from agent_runtime.workspaces import slot_env_scope

        workdir = lane.workdir
        with (attended_turn(turn.attended), _invocation(turn, lane),
              slot_env_scope(turn.slot_bindings, workdir.path if workdir.grounded else None)):
            return self._runner.run(self._request(turn, lane, prompt))

    def _request(self, turn: MissionChatTurn, lane: MissionChatLane, prompt: MissionChatPrompt) -> AgentRunRequest:
        return AgentRunRequest(**self._model_fields(turn, lane), **_lane_fields(turn, lane), **_session_fields(turn),
                               **_budget_fields(turn), **_prompt_fields(turn, lane, prompt))

    def _model_fields(self, turn: MissionChatTurn, lane: MissionChatLane) -> dict:
        """The request's profile, provider, model, API mode and reasoning effort."""

        return {
            "profile": lane.binding.hermes_profile,
            "provider": lane.provider,
            "model": lane.model,
            # The turn's one folded answer (``next_turn_model_selection``'s ``effective_api_mode``).
            "api_mode": turn.api_mode_override,
            "reasoning_effort": turn.reasoning_effort,
        }


def _invocation(turn: MissionChatTurn, lane: MissionChatLane) -> Any:
    """Whose turn an app function is called from: the chat, the turn and its agent, and with ``operator_origin`` the
    account and the install, so what it makes is placed under its reply."""

    return launcher_invocation(
        "operator", turn.chat_root, (turn.operator_origin or {}).get("turn_id") or turn.turn_id, origin=turn.operator_origin,
        persona_instance_id=turn.persona_instance_id, profile=lane.binding.hermes_profile)


def profile_persona_request(home: Path, message: str, *, default_provider: str | None, default_model: str | None,
                            max_wall_seconds: float | None = None, by_a_person: bool = False,
                            given: Callable[[AgentPersona, Any], dict] | None = None,
                            **turn_fields) -> tuple[ProfileAgentRunner, AgentRunRequest, Any] | None:
    """``(runner, request, invocation)`` the chat lane composes for the persona whose profile home is ``home``, for a
    turn another engine runs (the session authority's policy door, ``agent_runtime.chat_turn``), in
    ``workdir`` or, with none given, where the persona's chats work: the same lane, prompt, refusals and the persona's own wall, API-call and
    token budgets. ``invocation``, entered already and closed by the caller, names the turn to the app functions it calls
    and holds the chat's permission for it, spent when one given for a number of replies was used (``by_a_person``: a
    person sent the turn). ``given(persona, instance)`` answers the turn's folder and instructions, the agent copy's own
    skill list applied. None when no persona owns ``home``; two personas on one profile is no single policy, refused, and so
    is a removed copy's chat (``NotFound``): its folder and its own skill list went with it."""

    from agent_runtime.agents.identity.agent_store import profile_personas
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
    from agent_runtime.vocabulary import apply_instance_model_overrides

    personas = profile_personas(home)
    if not personas:
        return None
    if len(personas) > 1:
        raise ValueError(f"Agents {', '.join(sorted(p.id for p in personas))} share this profile, so no one "
                         "agent's rules govern its turn.")
    seat = turn_fields.get("persona_instance_id")  # none in a chat no agent copy is named in
    instance = _seat_of_the_chat(seat) if seat else None
    # MUTATION: keep the persona's list and test_an_agent_copys_own_skill_list_is_the_turns offers the persona's.
    persona = apply_instance_model_overrides(personas[0], instance)
    if given is not None:
        turn_fields.update(given(persona, instance))
    runtime = GPTPersonaRuntime(default_provider=default_provider, default_model=default_model)
    turn = MissionChatTurn(
        persona=persona, message=message, max_api_calls=persona.max_api_calls, max_total_tokens=persona.max_total_tokens,
        max_wall_seconds=persona.max_wall_seconds if max_wall_seconds is None else max_wall_seconds, **turn_fields)
    with ExitStack() as held:
        held.enter_context(turn_permission_scope(persona, turn.perm_session_id or "", by_a_person=by_a_person))
        lane = runtime._set_up_lane(turn)
        request = runtime._request(turn, lane, _assemble_prompt(turn))
        held.enter_context(_invocation(turn, lane))
        return runtime._runner, request, held.pop_all()


def _seat_of_the_chat(seat: str) -> Any:
    """The agent copy a chat names; None for the bare name of an agent that is here, which was no copy's record. Raises
    ``NotFound`` for a removed one, ``PersonaInstancesUnreadable`` for a record that does not read."""

    from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
    from agent_runtime.vocabulary import PersonaInstancesUnreadable

    store = PersonaInstanceStore()
    try:
        return store.get(seat)
    except FileNotFoundError:
        if (alias := instance_for_id(seat, store.list_all())) is not None:
            return alias[1]
        # MUTATION: refuse here too and test_an_old_chat_on_a_bare_name's chat sends no more.
        if store.hidden_copy_agent(seat) is not None:
            return None
        # MUTATION: go on with no copy and test_a_removed_copys_chat_runs_nothing's turn writes in the home folder.
        raise NotFound(seat) from None
    except (OSError, ValueError) as unread:
        raise PersonaInstancesUnreadable(seat) from unread


def agent_home(persona_id: str) -> Path | None:
    """The home of the agent's own profile, where its turns run and its skills load; None for an unknown agent or one
    with no profile of its own."""

    from agent_runtime.agents.identity.agent_store import AgentStore

    try:
        return resolve_persona_profile(AgentStore().get(persona_id)).profile_home
    except NotFound:
        return None


def profile_agent(home: Path, instance_id: object) -> tuple[str, str] | None:
    """``(persona id, canonical instance id)`` of the agent ``instance_id`` names when its persona owns the profile at
    ``home``; None for an unknown or retired instance, an unknown agent, or another profile's."""

    from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    found = instance_for_id(instance_id, PersonaInstanceStore().list_all()) if isinstance(instance_id, str) else None
    if found is None:
        return None
    own = agent_home(found[1].persona_id)
    return (found[1].persona_id, found[0]) if own is not None and own.resolve() == home.resolve() else None


def let_go_of_chat(session_id: str) -> list[str]:
    """No agent names the deleted chat as its current one any more; the ids of those that did. Never raises: the chat
    is gone already."""

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
    from agent_runtime.agents.identity.persona_assignments.vocabulary import CHAT_BINDING_CLEARED_REASON_DELETED

    try:
        store = PersonaInstanceStore()
        # MUTATION: answer [] and test_a_chat_changed_on_the_session_owner's agent names a chat that is gone.
        return [instance.id for instance in store.list_all() if store.clear_chat_session_binding(
            instance, session_id=session_id, reason=CHAT_BINDING_CLEARED_REASON_DELETED) is not None]
    except Exception:
        logger.warning("an agent may still name the deleted chat %s", session_id, exc_info=True)
        return []


def profile_seats(home: Path) -> list[Any]:
    """The agents (``PersonaInstance``) whose persona owns the profile at ``home``."""

    from agent_runtime.agents.identity.agent_store import profile_personas
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    owners = {p.id for p in profile_personas(home)}
    return [seat for seat in PersonaInstanceStore().list_all() if seat.persona_id in owners] if owners else []


def _turn_workdir(turn: MissionChatTurn) -> MissionChatWorkdir:
    """Repo grounding for this turn (G6), handed to the EXISTING ``AgentRunRequest.workdir`` seam.

    ``profile_runner`` chdirs and exports ``TERMINAL_CWD`` under its workdir lock. Ungrounded keeps
    the process cwd; a configured path that does not exist degrades to it and is a typed row, never a
    failed turn. The turn context resolves it once and hands it down (D1.12 S1); only a caller that
    hands none resolves it here."""

    if turn.workdir is not None:
        return turn.workdir
    return mission_chat_workdir_for_persona(
        turn.persona, workspace_agents_path=turn.workspace_agents_path, primary_slot_path=turn.primary_slot_path,
        chat_folder_path=chat_folder_path_for(turn.persona_instance_id, turn.root_chat_session_id or turn.session_id),
    )


def _assemble_prompt(turn: MissionChatTurn) -> MissionChatPrompt:
    """The turn's byte-stable system message and its user message (HUD and skill preload ride the latter)."""

    return MissionChatPrompt(
        system_message=mission_chat_surface_message(
            turn.persona, turn.surface_prompt, workspace_agents_content=turn.workspace_agents_content),
        user_message=_mission_chat_user_message(
            turn.message, turn.situational_hud_content, preloaded_skill_prompt=turn.preloaded_skill_prompt),
    )


def _lane_fields(turn: MissionChatTurn, lane: MissionChatLane) -> dict:
    """The request's tool scope, context opt-ins, skills and workdir."""

    persona, bundle, workdir = turn.persona, lane.bundle, lane.workdir
    return {
        "terminal_envelope_scope": lane.envelope_scope,
        "mcp_admission": bundle.admission,
        "enabled_toolsets": list(bundle.enabled_toolsets),
        "blocked_tool_names": list(bundle.blocked_tool_names),
        "chat_lane_defer_tools": list(bundle.defer_tools),
        "disabled_toolsets": list(bundle.disabled_toolsets) or None,  # the bundled edition's
        "quiet_mode": True,
        # Respect the persona's workspace-context opt-in. Isolated
        # personas get repo context through skills or explicit reads.
        "skip_context_files": not bool(getattr(persona, "include_core_context_files", False)),
        # Profile memory carries identity; borrowing a profile's
        # capabilities must not implicitly borrow its worldview.
        "skip_memory": not bool(getattr(persona, "include_profile_memory", False)),
        "platform": PERSONA_CHAT_SCRATCH_SOURCE,
        "skill_surface": "mission_chat",
        "skill_root_node_mode": False,
        # The agent's skill pointers, bound for the run (``operator_turn_policy``): its list, then its
        # workspace's, so a pointed skill ``skill_view`` loads mid-chat resolves in its own folder.
        # MUTATION: drop this argument and
        # test_a_realm_skill_loaded_mid_chat_resolves_on_the_chat_turn reddens.
        "skills": [str(pointer) for pointer in agent_skill_pointers(
            persona.skills, _instance_workspace_id(turn.persona_instance_id))],
        "scoped_skill_index": True,
        "runtime_root": roots.store_root(),
        "workdir": Path(workdir.path) if workdir.grounded else None,
    }


def _session_fields(turn: MissionChatTurn) -> dict:
    """The request's session, cache-scope, transcript and instance identity."""

    return {
        "session_id": turn.session_id,
        # session_id above is the chat's native tip, which moves when
        # compression rotates it, and the ChatGPT-Codex prompt cache is
        # scoped by the session_id / x-client-request-id HTTP headers.
        # Feed the STABLE chat session identity (perm_session_id — the id
        # that names the turn store / observability session) as the
        # header-only cache_scope_id so the warm prefix survives across
        # turns. Header/routing value ONLY — never a transcript-load key
        # (T10c). Worker/mission-run lanes leave this unset. h-prompt S6:
        # scoped to the persona INSTANCE so a new chat's first turn hits
        # the bucket the instance's previous chat filled (R5).
        "cache_scope_id": persona_cache_scope_id(turn.persona_instance_id, turn.perm_session_id),
        "tool_execution_scope_id": turn.chat_root,
        "conversation_history": turn.conversation_history,
        "reuse_current_user_message": turn.reuse_current_user_message,
        "user_image_paths": tuple(turn.user_image_paths or ()),
        "persona_chat_user_finish_reason": turn.relay_sender_marker,
        "root_chat_session_id": turn.chat_root,
        "turn_account": turn.turn_account,
        "requested_by_session": turn.requested_by_session or None,
        "client_message_id": turn.client_message_id,
        "turn_id": turn.turn_id,
        "persona_instance_id": turn.persona_instance_id,
        "persona_chat_runtime_registry": turn.runtime_registry,
        "persona_chat_runtime_signature": turn.runtime_signature,
        "persona_chat_runtime_signature_components": turn.runtime_signature_components,
        "persona_chat_native_revision": turn.native_revision,
    }


def _budget_fields(turn: MissionChatTurn) -> dict:
    """The request's compression overrides, wall/call/token budget and any QA limit overrides."""

    return {
        "compression_threshold_tokens_override": turn.compression_threshold_tokens_override,
        "compression_protect_first_n_override": turn.compression_protect_first_n_override,
        "compression_protect_last_n_override": turn.compression_protect_last_n_override,
        "max_wall_seconds": turn.max_wall_seconds,
        "max_api_calls": turn.max_api_calls,
        "max_total_tokens": turn.max_total_tokens,
        **_qa_request_fields(turn.qa_turn_overrides),
    }


def _prompt_fields(turn: MissionChatTurn, lane: MissionChatLane, prompt: MissionChatPrompt) -> dict:
    """The request's messages and the callbacks that stream, stage notes, capture clarify and trace."""

    return {
        # Byte-stable system prompt (T5 + T9a): the volatile Runtime
        # Situation HUD *and* the queued-skill preload ride the operator's
        # user turn, not the codex ``instructions``, so the cross-turn
        # prompt cache prefix survives every follow-up turn — including a
        # turn on which the operator loads a skill mid-conversation. See
        # ``_mission_chat_user_message`` / ``mission_chat_surface_message``.
        "user_message": prompt.user_message,
        "system_message": prompt.system_message,
        "stream_callback": turn.stream_callback,
        # On a continuing chat the stored first-turn prompt is reused, so a changed
        # surface prompt rides this turn's tail instead (agent_runtime.chat_turn.engine.surface_prompt_note).
        # An interrupting message's note is staged first (agent_runtime.chat_turn.engine.turn_interruption_note).
        "agent_ready_callback": with_interruption_note(
            with_surface_prompt_note(
                turn.agent_ready_callback,
                surface_prompt=turn.surface_prompt,
                system_message=prompt.system_message,
                conversation_history=turn.conversation_history,
            ),
            interrupted=turn.interrupted,
        ),
        "clarify_callback": lane.clarify_capture.callback,
        # Key chat trace on the chat ROOT: session_id is the native tip
        # (it moves at a compression), while the permission/session
        # lineage lives on perm_session_id, the persona instance's session.
        "progress_callback": lane.trace_sink.callback() if lane.trace_sink is not None else None,
    }


def _settle_mission_chat_turn(result, turn: MissionChatTurn, lane: MissionChatLane) -> AgentRunResult:
    """A finished mission-chat turn's settlement: its reasoning usage traced, and its clarify request and workdir receipt on ``result.raw``."""

    if lane.trace_sink is not None:
        lane.trace_sink.record_reasoning_usage(getattr(result, "reasoning_window", None))
    if lane.clarify_capture.requested and isinstance(result.raw, dict):
        result.raw["clarify_request"] = lane.clarify_capture.request
    if isinstance(result.raw, dict):
        # Per-turn receipt of where the turn actually ran (and of any
        # configured-but-unusable path it degraded past). The caller records
        # it beside the turn's other receipts (the settle persist, under the same key, on the
        # turn's durable record only); the persona-level preview
        # carries the same typed rows in ``requirement_failures``.
        result.raw[TURN_WORKDIR_KEY] = lane.workdir.receipt()
    return result


def turn_provider_model(
    provider_override: str | None, model_override: str | None,
    default_provider: str | None, default_model: str | None,
) -> tuple[str, str]:
    """The provider and model a mission-chat turn runs on: the turn's folded selection, then the runtime default.

    One precedence for the run and for the pasted-image vision admission that must ask about the same model.
    A persona holds no model (its profile does, folded into the selection)."""
    provider = provider_override or default_provider
    model = model_override or default_model or ""
    return provider, model


def mission_chat_envelope_scope(
    persona: AgentPersona, session_id: str | None, lane_bundle: ChatLaneBundle
) -> TerminalEnvelopeScope:
    """The terminal-envelope scope of one Mission Control chat turn — the send
    path's and the prewarm's ONE construction, so the actor a prewarm builds and
    the turn that reuses it are scoped by the same answer."""
    # Lane/role identity for the terminal safety envelope. Bound for the
    # WHOLE run so envelope enforcement on this lane is deterministic and
    # operator-governed instead of keyed on whether the persona happens to
    # bind a Hermes profile (the historical fail-open/fail-closed split —
    # see agent_runtime/tool_guards/terminal_envelope.py). Carrying the runtime root on
    # the scope also means the decision receipt lands even for a persona
    # that never exports HERMES_AGENT_RUNTIME_ROOT.
    #
    # The scope also carries this turn's PERMISSION MODE (operator ruling
    # 2026-08-09): an unbounded run is granted the grantable command classes
    # by mode rather than by a per-role config stanza, and every such command
    # still writes a receipt naming the mode. Stamped from the same resolve
    # the schema plane used, so "what tools the turn has" and "what commands
    # it may run" cannot come from two different answers.
    return terminal_envelope_scope_for_persona(
        persona,
        lane=LANE_MISSION_CHAT,
        session_id=session_id,
        runtime_root=roots.store_root(),
        permission_mode=lane_bundle.permission_mode,
    )


def _assert_turn_provider_health(provider: str, model: str, api_mode: str | None) -> None:
    """Provider health for the provider/model this turn will actually run on."""
    from agent_runtime.vocabulary import ModelChoice

    assert_provider_health_for_model(ModelChoice(provider=provider, model=model, api_mode=api_mode))


def mission_chat_surface_message(
    persona: AgentPersona,
    surface_prompt: str | None,
    *,
    workspace_agents_content: str | None = None,
) -> str:
    """Compose the operator-chat system message (the codex ``instructions``):
    the persona's first-person identity block first, then the non-negotiable
    operative rules, then the operator's optional per-session surface prompt.
    The identity block gives the channel its selected runtime persona, the
    profile's own SOUL overlay supplies durable character and voice, and the
    rules always apply so the anti-fabrication invariant holds even when the
    operator supplies a session surface override.

    BYTE-STABILITY INVARIANT (T5, 2026-07-18): every part of this string must be
    byte-identical across every turn of a conversation, so the codex transport's
    ``prompt_cache_key = sha256(instructions + tools)`` stops rotating and the
    ~13K-token stable prefix (system prompt + tool schema) hits the cross-turn
    prompt cache. The identity/rules are static; the persona SOUL, workspace
    AGENTS.md, and operator surface prompt change only when their source
    actually changes. A continuing chat does not rebuild for that: upstream
    reuses the prompt stored on its first turn, and a changed surface prompt
    reaches the model on the turn's tail instead
    (:mod:`agent_runtime.chat_turn.engine.surface_prompt_note`).
    The Runtime Situation HUD — whose roster/scope/mission state rotated every
    turn — is deliberately NOT here anymore: it rides the operator's user turn
    instead (see ``_mission_chat_user_message``). Do NOT reintroduce per-turn
    volatile text into this builder; it re-bills the whole prefix every turn.
    (T9a, 2026-07-18: the queued-skill preload — the secondary content-driven
    invalidation vector T5 flagged — was likewise moved OUT of this builder onto
    the operator user turn via ``_mission_chat_user_message``. It must NOT come
    back here: loading a skill mid-conversation would otherwise rotate the whole
    stable prefix for that turn.)"""

    identity = mission_chat_identity_prompt(persona)
    operator_surface = (surface_prompt or "").strip()
    workspace_agents = (workspace_agents_content or "").strip()
    rules = mission_chat_operative_rules()
    # The persona's OWN SOUL is the profile-owned identity layer between the
    # Mission Control identity hat and the channel rules: the bound profile's
    # `SOUL.md` (or a shipped agent's build SOUL), via `mission_chat_soul_overlay`.
    # `{user}` becomes the signed-in account's name here, at turn time; the stored SOUL keeps the
    # placeholder (RT-BUNDLED-NEKO-USER-INJECTOR). A rename reaches a NEW chat; a running one keeps its prompt.
    soul = fill_user(mission_chat_soul_overlay(persona))
    from agent_runtime.agents.identity.edits.instructions import read_instructions
    guidance = read_instructions(persona)
    parts = [identity, soul or "", rules]
    if guidance:
        parts.append("Operator guidance (subject to the channel rules):\n" + guidance)
    if workspace_agents:
        parts.append(MISSION_CHAT_WORKSPACE_AGENTS_PREAMBLE + workspace_agents)
    if operator_surface:
        parts.append(operator_surface)
    return "\n\n".join(part for part in parts if part)


def _mission_chat_user_message(
    message: str,
    situational_hud_content: str | None = None,
    *,
    preloaded_skill_prompt: str | None = None,
) -> str:
    """Compose the operator turn's user message: the operator's message (the
    chat history is NOT in it — it travels beside it as the structured
    ``conversation_history``), then the queued-skill preload (when
    the operator loaded a skill this turn), then the per-turn Runtime Situation
    HUD.

    Why the HUD *and* the skill preload ride here and not in the system prompt:
    the codex transport keys its cross-turn prompt cache on
    ``sha256(instructions + tools)``. A HUD whose roster / scope / mission state
    rotates every turn — e.g. ``QA Agent`` vs ``QA Agent (2)`` — would evict the
    ~13K-token stable prefix on every follow-up turn's first call; likewise a
    skill preload layered into ``instructions`` (T5's flagged secondary
    invalidation vector) would rotate the whole prefix on any turn the operator
    loads a skill. Riding both in the operator's user turn keeps the system
    prompt byte-stable for the life of the conversation while still giving the
    model the loaded skill and the same live picture the operator sees.

    Placement is load-bearing: the skill preload and HUD TRAIL the history +
    current operator message rather than leading it, and the HUD stays last. The
    user turn is already per-turn volatile (history grows, the message changes),
    so appending these at its tail keeps the append-only, cache-friendly ordering
    the spec requires — a volatile block ahead of the history would push it
    earlier in the (already uncached) input. This mirrors Hermes's own per-turn
    ephemeral-context injection, which appends recall / plugin context onto the
    current user turn rather than mutating the cached system prompt
    (agent/conversation_loop.py), and the skill-command pattern that injects the
    loaded skill as a user message to preserve caching (agent/skill_commands.py).

    Transport note: on the codex Responses path a mid-conversation ``system``
    message is dropped by the input converter and two consecutive ``user`` items
    violate the role-alternation invariant, so neither the HUD nor the skill
    preload can be a distinct non-user message without either vanishing or
    breaking alternation. Folding them onto the operator user turn is the
    transport-safe realization of "a per-turn message adjacent to the current
    operator message."
    """

    skill_prompt = (preloaded_skill_prompt or "").strip()
    hud = (situational_hud_content or "").strip()
    body = message if isinstance(message, str) else ("" if message is None else str(message))
    parts = [body, skill_prompt, hud]
    return "\n\n".join(part for part in parts if part)


def _chat_trace_sink(
    *,
    session_id: str | None,
    persona: AgentPersona,
    turn_id: str | None = None,
    before_first_trace: Callable[[dict], None] | None = None,
    on_trace: Callable[[dict], None] | None = None,
) -> ChatProgressSink | None:
    """Build the sink whose ``callback()`` is the runner ``progress_callback``: it
    records a chat turn's tool calls as redaction-safe trace events keyed on
    the chat session.

    ``turn_id`` is the turn's canonical identity (the operator's
    ``client_message_id`` token); it is stamped on every recorded event so the
    snapshot projections carry one reconciliation key for the whole turn.

    Returns ``None`` when there is no session to key on (e.g. a sandbox run with
    no durable chat), which leaves the chat turn's telemetry exactly as it was
    before — no run row is created, nothing is persisted. The turn keeps the
    sink to store the turn-end reasoning counts
    (``ChatProgressSink.record_reasoning_usage``).
    """

    if not session_id and on_trace is None:
        return None
    return ChatProgressSink(
        session_id=session_id or "",
        persona_id=getattr(persona, "id", None),
        turn_id=turn_id,
        before_first_trace=before_first_trace,
        on_trace=on_trace,
    )
