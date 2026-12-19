"""The first turn's request, assembled ahead of it: the exact ``AgentRunRequest`` a chat's first turn builds."""

from __future__ import annotations

import logging
from typing import Any, NamedTuple

from agent_runtime.chat_turn.warmup.chat_actor_prewarm_outcomes import (
    OUTCOME_SKIPPED_NO_CHAT_ROOT,
    OUTCOME_SKIPPED_PERSONA_UNRESOLVED,
    OUTCOME_SKIPPED_PROFILE_UNREADY,
)

__layer__ = "lanes"

logger = logging.getLogger(__name__)


class PrewarmRefused(Exception):
    """An ordinary, typed refusal from :func:`prepare_first_turn_request`."""

    def __init__(self, outcome: str):
        super().__init__(outcome)
        self.outcome = outcome


def prepare_first_turn_request(root: str, instance: Any, resolvers: Any) -> tuple[Any, Any]:
    """Assemble the EXACT ``AgentRunRequest`` this chat's first turn would build.

    Every value here is produced by the same authority the send path uses, one
    step per job: the persona as the turn folds it, the model the next reply runs
    on, its workspace, the actor's reuse signature, then the request. A private
    copy of any of those answers is a second answer that would drift from the
    first exactly when it mattered (the drift is silent — it costs a rebuild, not
    an error). The authorities are imported function-local because this module is
    imported at serve boot.
    """

    from agent_runtime.chats import resolve_instance_chat_scope
    from agent_runtime.chat_turn.engine.profile_runner.runner import ProfileAgentRunner
    from agent_runtime.chats import persona_session_db_for

    cfg, persona, instance, binding = _persona_as_the_turn_folds_it(root, instance)
    # The root's own head (its instance's), the store its first turn writes.
    session_db = persona_session_db_for(resolve_instance_chat_scope(instance))
    model = _next_reply_model(session_db, root, persona, cfg, instance)
    workspace = _first_turn_workspace(resolvers, persona, instance, chat_session_id=root)  # ONE slot/workdir resolve (C2)
    signature = _actor_signature(root, persona, instance, cfg, session_db, model, workspace, resolvers)
    request = _prewarm_request(root, persona, instance, binding, session_db, model, workspace, signature, resolvers)
    return request, ProfileAgentRunner(session_db=session_db)


def _persona_as_the_turn_folds_it(root: str, instance: Any) -> tuple[Any, Any, Any, Any]:
    """The config, the persona with its instance's model overrides folded in, the stamped instance and the
    profile binding; refused when the chat has no root, the persona is gone or its profile is missing."""

    from agent_runtime.agents import persona_by_id, resolve_persona_profile
    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.vocabulary import apply_instance_model_overrides

    if instance is None:
        instance = _instance_for_root(root)
    if instance is None:
        raise PrewarmRefused(OUTCOME_SKIPPED_NO_CHAT_ROOT)
    cfg = load_agent_runtime_config()
    persona = persona_by_id(cfg, str(getattr(instance, "persona_id", "") or ""))
    if persona is None:
        raise PrewarmRefused(OUTCOME_SKIPPED_PERSONA_UNRESOLVED)
    instance = _instance_as_the_send_path_stamps_it(persona, instance, root)
    # The send path folds the instance model-override tier into the persona
    # BEFORE it resolves anything else (persona_commands: `persona =
    # apply_instance_model_overrides(persona, instance)`), and the folded
    # persona is what reaches both the signature and the runtime. Folding it
    # anywhere but here would key the actor on a persona nobody runs.
    persona = apply_instance_model_overrides(persona, instance)
    binding = resolve_persona_profile(persona)
    if binding.readiness == "missing_profile":
        raise PrewarmRefused(OUTCOME_SKIPPED_PROFILE_UNREADY)
    return cfg, persona, instance, binding


class _NextReplyModel(NamedTuple):
    """The model the chat's next reply runs on: the turn's one folded selection and the provider/model it names."""

    session_model_config: Any
    selection: dict
    provider: Any
    model: str


def _next_reply_model(session_db: Any, root: str, persona: Any, cfg: Any, instance: Any) -> _NextReplyModel:
    """The one answer the turn folds (RT-THE-MODEL-A-CHAT-SHOWS-IS-THE-MODEL-ITS-NEXT-REPLY-RUNS-ON): a
    dispatched thread's inherited model is the one warmed, so its first reply pays no rebuild. Refused when a
    turn on it would refuse before it ran: warming an actor it cannot use is work for nobody."""

    from agent_runtime.chats import chat_session_model_config, next_turn_model_selection
    from agent_runtime.providers import assert_provider_health_for_persona

    selection = next_turn_model_selection(
        session_db=session_db, session_id=root, persona=persona, config=cfg, instance=instance,
    )
    provider = selection.get("effective_provider") or getattr(persona, "provider", None)
    model = selection.get("effective_model") or getattr(persona, "model", None) or ""
    try:
        _assert_provider_health(assert_provider_health_for_persona, persona, provider, model)
    except Exception:
        raise PrewarmRefused(OUTCOME_SKIPPED_PROFILE_UNREADY)
    return _NextReplyModel(chat_session_model_config(session_db, root), selection, provider, model)


class _ActorSignature(NamedTuple):
    composite: Any
    components: Any


def _actor_signature(
    root: str, persona: Any, instance: Any, cfg: Any, session_db: Any, model: _NextReplyModel, workspace: Any,
    resolvers: Any,
) -> _ActorSignature:
    """Composed, then folded exactly as the turn folds it: the composite is the
    reuse key, the per-component digests ride along so the first real turn's
    refusal (if any) names the component that moved. Seeding them HERE is
    what makes the prewarm-vs-turn half of that diff answerable at all — an
    entry with no component map can only report that the composite changed."""

    from agent_runtime.chat_turn.engine.mission_chat_actor_reuse_key import (
        mission_chat_runtime_signature_components,
        mission_chat_runtime_signature_from_components,
    )

    components = mission_chat_runtime_signature_components(
        persona=persona,
        instance=instance,
        config=cfg,
        session_id=root,
        session_model_config=model.session_model_config,
        model_selection=model.selection,
        # No ``--agents-file``: see the module docstring's "what it will not do".
        # A chat with no workspace selection matches exactly; a workspace-bound
        # one rebuilds on its first turn and costs what it costs today — and now
        # says so, as ``resident_rebuild_component_workspace_agents``.
        workspace_agents_receipt=workspace.receipt,
        surface_prompt="",
        resolvers=resolvers,
    )
    return _ActorSignature(mission_chat_runtime_signature_from_components(components), components)


def _prewarm_request(
    root: str, persona: Any, instance: Any, binding: Any, session_db: Any, model: _NextReplyModel,
    workspace: Any, signature: _ActorSignature, resolvers: Any,
) -> Any:
    """The first turn's ``AgentRunRequest``, marked prewarm-only."""

    from pathlib import Path

    from agent_runtime.agents import PERSONA_CHAT_SCRATCH_SOURCE, mission_chat_envelope_scope
    from agent_runtime.chat_tools import resolve_chat_lane_bundle as chat_lane_bundle
    from agent_runtime.chat_turn.engine.mission_chat_actor_reuse_key import mission_chat_runtime_signature_digests
    from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest
    from agent_runtime.install_roots import roots as install_roots_paths
    from agent_runtime.chats import persona_chat_runtime_registry
    from agent_runtime.chats import persona_chat_native_revision, persona_chat_native_tip
    from agent_runtime.skills import agent_skill_pointers

    lane_bundle = chat_lane_bundle(persona, session_id=root)
    return AgentRunRequest(
        prewarm_only=True,
        profile=binding.hermes_profile,
        provider=model.provider,
        model=model.model,
        api_mode=model.selection.get("effective_api_mode"),
        reasoning_effort=(model.selection.get("chat_reasoning_effort")
                          or getattr(instance, "reasoning_effort", None)),
        terminal_envelope_scope=mission_chat_envelope_scope(persona, root, lane_bundle),
        mcp_admission=lane_bundle.admission,
        enabled_toolsets=list(lane_bundle.enabled_toolsets),
        blocked_tool_names=list(lane_bundle.blocked_tool_names),
        disabled_toolsets=list(lane_bundle.disabled_toolsets) or None,  # the bundled edition's
        quiet_mode=True,
        skip_context_files=not bool(getattr(persona, "include_core_context_files", False)),
        skip_memory=not bool(getattr(persona, "include_profile_memory", False)),
        platform=PERSONA_CHAT_SCRATCH_SOURCE,
        system_message=_first_turn_system_message(persona, workspace),
        first_turn_warm_steps=resolvers.first_turn_warm_steps,
        skill_surface="mission_chat",
        skill_root_node_mode=False,
        # The agent's skill pointers, bound for the run (``operator_turn_policy``): its list, then its workspace's.
        skills=[str(pointer) for pointer in agent_skill_pointers(
            getattr(persona, "skills", None), getattr(instance, "workspace_id", None))],
        # The tip and the revision the FIRST turn will pass to ``acquire``, read from the same helpers that turn
        # calls; a chat written between this read and that turn rebuilds, which is correct — its history moved.
        session_id=persona_chat_native_tip(session_db, root),
        **_prompt_surface_kwargs(instance, root, lane_bundle),
        tool_execution_scope_id=root,
        root_chat_session_id=root,
        persona_chat_runtime_registry=persona_chat_runtime_registry(),
        persona_chat_runtime_signature=signature.composite,
        persona_chat_runtime_signature_components=mission_chat_runtime_signature_digests(signature.components),
        persona_chat_native_revision=persona_chat_native_revision(session_db, root),
        runtime_root=install_roots_paths.store_root(),
        workdir=Path(workspace.workdir.path) if workspace.workdir.grounded else None,
        # Every callback stays None. A prewarm has no operator watching it, no
        # stream to feed and no turn record to decorate; the resident actor's
        # per-turn handles are (re)bound by
        # ``_prepare_resident_persona_chat_agent`` on the first real turn, which
        # is the seam that exists for exactly this.
    )


def _assert_provider_health(assert_fn: Any, persona: Any, provider: Any, model: Any) -> None:
    """``assert_provider_health_for_persona`` against the EFFECTIVE model tier.

    Mirrors ``mission_chat_reply``: the health check runs on a copy carrying the
    provider/model this run would actually use, never on the roster row's
    declared pair.
    """

    from agent_runtime.vocabulary import AgentPersona

    health_persona = AgentPersona(
        **{
            field: getattr(persona, field)
            for field in getattr(persona, "__dataclass_fields__", {})
        }
    )
    health_persona.provider = provider
    health_persona.model = model
    assert_fn(health_persona)


def _instance_as_the_send_path_stamps_it(persona: Any, instance: Any, root: str) -> Any:
    """*instance* after the store write the send path makes before it signs.

    h-turn1-conn. The send path used to run ``PersonaInstanceStore.ensure_for_personas``
    on every non-auxiliary turn, re-stamping the persona's hidden copy before it signed, and
    the prewarm made the same write first so both signed one row. The send path writes
    nothing before it signs since RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT, so
    the prewarm re-reads the row as it is on disk. Fail-open: the instance as given.
    """

    from agent_runtime.chats import is_auxiliary_chat
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import is_runtime_persona

    instance_id = str(getattr(instance, "id", "") or "")
    if not instance_id or is_auxiliary_chat(instance_id, root) or not is_runtime_persona(persona):
        return instance
    try:
        return PersonaInstanceStore().get(instance_id)
    except Exception:
        logger.debug("prewarm could not re-read instance %s after the send path's stamp", instance_id,
                     exc_info=True)
        return instance


def _instance_for_root(root: str) -> Any:
    """The persona instance whose bound chat root is *root*, else the one its id names.

    The second rung is Home's ready chat (``home_next_chat``): minted UNSELECTED, so no instance
    has it bound, and its prewarm answered ``skipped_no_chat_root`` (read live on the QA serve
    2026-11-23: every first message rebuilt its agent, ``resident_actor_reused=0``). A minted
    chat id names its owner (``persona_chat_<instance>_<12 hex>``)."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import chat_session_owner_instance_id

    try:
        instances = PersonaInstanceStore().list_all()
    except Exception:
        return None
    for instance in instances:
        bound = str(
            getattr(instance, "default_chat_session_id", None) or ""
        ).strip()
        if bound == root:
            return instance
    owner = chat_session_owner_instance_id(root)
    # MUTATION: return None here and test_an_unselected_ready_chat_is_prewarmed_for_its_owner reddens.
    return next((instance for instance in instances if instance.id == owner), None) if owner else None


class _FirstTurnWorkspace(NamedTuple):
    """The first turn's workspace facts, from ONE ``_turn_workspace`` resolve."""

    content: str | None
    receipt: dict[str, Any] | None
    workdir: Any


def _first_turn_workspace(
    resolvers: Any, persona: Any, instance: Any, *, chat_session_id: str | None = None
) -> _FirstTurnWorkspace:
    """The turn's own workspace resolve (slot dedup included, D1.12), once per prepare.

    ``content`` is what the turn folds into its system message under an assignment (None
    without one: the launcher's per-turn ``--agents-file`` is never guessed, module
    docstring); ``receipt`` the repo-slot receipt the signature folds (build plan §3.3);
    ``workdir`` the grounding the turn resolves from the same inputs (D1.12 S1) -- the chat's
    own folder (``chat_session_id``, chat-folder rung 4) included, or the prewarmed prompt
    names a cwd the turn does not run in and is discarded as ``runtime_identity_changed``."""

    from agent_runtime.chat_turn.engine.mission_chat_workspace_context import _turn_workspace, workspace_content

    slot_context, _agents, receipt, workdir, category_context = _turn_workspace(
        resolvers, persona, instance, None, chat_session_id=chat_session_id)
    content = workspace_content(slot_context, None, category_context)
    return _FirstTurnWorkspace(content, receipt, workdir)


def _prompt_surface_kwargs(instance: Any, root: str, lane_bundle: Any) -> dict[str, Any]:
    """The prompt-surface inputs the first turn passes, from the turn's own setters (h-prompt S1/S3/S6).

    The deferred tools, the persona's skill selection and the instance-scoped prompt
    cache key -- each from the one helper the turn path uses, so the warmed actor's
    request matches the first turn's byte for byte."""

    from agent_runtime.providers import persona_cache_scope_id

    return {
        "chat_lane_defer_tools": list(lane_bundle.defer_tools),
        "cache_scope_id": persona_cache_scope_id(getattr(instance, "id", None), root),
        "scoped_skill_index": True,
    }


def _first_turn_system_message(persona: Any, workspace: _FirstTurnWorkspace) -> str:
    """The system message the first turn will pass, through the turn's own builder (h-turn1 A3).

    The prompt the prewarm builds from it is the one that turn adopts, and it adopts
    only on a byte-equal message -- so this is the turn's builder, never a copy."""

    from agent_runtime.agents import mission_chat_surface_message

    return mission_chat_surface_message(persona, "", workspace_agents_content=workspace.content)


__all__ = [
    "PrewarmRefused",
    "prepare_first_turn_request",
]
