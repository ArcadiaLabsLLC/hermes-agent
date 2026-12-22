"""Stage 2: the resident chat actor is built BEFORE the operator's first message.

What has to be true for this to be worth anything, in order of how badly each
one bites when it is false:

1. **The prewarmed actor is REUSED by the next real turn.** ``acquire`` reuses
   only on a byte-equal signature and revision; a mismatch CLOSES the entry and
   rebuilds, so a prewarm whose key the turn does not reproduce is pure cost —
   worse than none. The live 2026-08-23T14:45:14Z record
   (``resident_rebuild_runtime_signature_changed``) is what that failure looks
   like in the field.
2. **The signature is the TURN's, computed by the turn's own function.** Not an
   equal one — the same one. The parity gate below is the whole reason
   ``mission_chat_runtime_signature`` is public.
3. **The prewarm runs no turn.** Construction and registration, then stop: no
   conversation, no provider call, no ``agent_ready``.
4. **It yields to real work.** ``WORKDIR_LOCK`` serializes every run in the
   process; a prewarm holding it while an operator message arrives would ADD the
   construction to that turn instead of removing it.
5. **It is inert without a registry.** A CLI one-shot must not pay it, must not
   start a thread, and must not warm anything it cannot store.
"""

from __future__ import annotations
from agent_runtime.chats import bind_chat

import io
import threading
from dataclasses import dataclass

import pytest

from tests._downstream.split_package_source import patch_where_bound
from agent_runtime.prompt_observability import chat_turn_resolvers

from agent_runtime.chat_turn import persona_chat_actor_prewarm as prewarm_module
from agent_runtime.chat_turn.engine import chat_actor_construction_spans
from agent_runtime.chat_turn.warmup import chat_actor_boot_pass, chat_actor_first_turn_request
from agent_runtime import runtime_config as runtime_config
from agent_runtime.chats import persona_chat_continuity
from agent_runtime.chat_turn.engine.profile_runner import workdir
from agent_runtime.agents import persona_assignments
from agent_runtime.chat_turn import OUTCOME_ALREADY_RESIDENT, OUTCOME_REGISTRY_OFF, OUTCOME_SKIPPED_NO_CHAT_ROOT, OUTCOME_SKIPPED_TURN_ACTIVE, OUTCOME_WARMED, prewarm_chat_actor, prewarm_chat_actors_on_boot, request_chat_actor_prewarm
from agent_runtime.chat_turn.warmup.chat_actor_boot_pass import _boot_candidates
from agent_runtime.chats import PersonaChatRuntimeRegistry
from agent_runtime.chat_turn import AgentRunRequest, ProfileAgentRunner, ProfileRunnerError, agent_runs_in_flight
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy


# ── fakes ────────────────────────────────────────────────────────────────────


class _Agent:
    """The same construction-counting fake shape ``test_send_path_runner_reuse``
    uses, plus a record of whether a conversation was ever run on it."""

    constructed = 0

    def __init__(self, **kwargs):
        type(self).constructed += 1
        self.kwargs = kwargs
        self.conversations = 0
        self.session_id = kwargs.get("session_id") or "session_fake"
        self.provider = kwargs.get("provider")
        self.model = kwargs.get("model")
        self.base_url = "https://example.invalid/v1"
        self.messages = []
        self._persist_user_message_idx = None
        self.status_callback = kwargs.get("status_callback")
        self.max_iterations = kwargs.get("max_iterations")
        self.cache_scope_id = kwargs.get("cache_scope_id")
        self.tool_progress_callback = kwargs.get("tool_progress_callback")
        self.tool_start_callback = kwargs.get("tool_start_callback")
        self.tool_complete_callback = kwargs.get("tool_complete_callback")
        self.clarify_callback = kwargs.get("clarify_callback")

    def run_conversation(self, user_message, system_message=None, task_id=None, **kw):
        self.conversations += 1
        return {
            "final_response": "ok",
            "session_id": self.session_id,
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "messages": [{"role": "assistant", "content": "ok"}],
            "api_calls": 1,
            "total_tokens": 3,
        }


@pytest.fixture(autouse=True)
def _reset_constructed():
    _Agent.constructed = 0
    yield
    _Agent.constructed = 0


@pytest.fixture(autouse=True)
def _drain_pending():
    """The module's queue is process-global; keep tests from inheriting it."""

    prewarm_module._ACTORS.reset()
    yield
    prewarm_module._ACTORS.reset()


@pytest.fixture
def stub_runtime(monkeypatch):
    def _resolve(requested, target_model):
        return {
            "provider": requested,
            "model": target_model,
            "api_mode": "codex_responses",
        }

    monkeypatch.setattr(
        "agent_runtime.chat_turn.engine.operator_turn_runtime.resolve_runtime_provider", _resolve
    )


def _request(*, prewarm_only, registry, signature="sig-1", revision="rev-1", **overrides):
    fields = dict(
        prewarm_only=prewarm_only,
        profile=None,
        provider="openai-codex",
        model="gpt-5.6-luna",
        api_mode="codex_responses",
        session_id="session_1",
        root_chat_session_id="chat_root_1",
        persona_chat_runtime_registry=registry,
        persona_chat_runtime_signature=signature,
        persona_chat_native_revision=revision,
        user_message="operator asks",
        task_id="turn_1",
    )
    fields.update(overrides)
    return AgentRunRequest(**fields)


# ── (1) the point: the next real turn reuses what the prewarm built ─────────


def test_the_first_real_turn_after_a_prewarm_constructs_nothing(stub_runtime):
    """§2.3's 3.0-3.6 s moves off the turn's critical path, or nothing does.

    *Killing mutation:* have ``prewarm`` skip ``acquire`` (construct and
    discard). *Probed field:* ``constructed``, plus the runner's own
    ``resident_actor_reused`` receipt — the one the turn record's
    ``agent_init_cold`` is derived from.
    """

    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=_Agent)

    timing = runner.prewarm(_request(prewarm_only=True, registry=registry))
    assert _Agent.constructed == 1
    assert timing["resident_actor_reused"] == 0

    result = runner.run(_request(prewarm_only=False, registry=registry))

    assert _Agent.constructed == 1, "the operator's first message built nothing"
    assert result.profile_timing["resident_actor_reused"] == 1
    assert "agent_construct_ms" not in result.profile_timing
    assert not any(key.startswith("resident_rebuild_") for key in result.profile_timing)


def test_a_prewarm_under_a_signature_the_turn_does_not_reproduce_is_discarded(
    stub_runtime,
):
    """The failure mode this stage is one mistake away from, pinned as a fact.

    Stated as a test rather than a comment because it is the reason the
    signature is computed by the turn's own function: a prewarm keyed on
    ANYTHING the turn re-derives differently costs a construction and then a
    rebuild.
    """

    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=_Agent)

    runner.prewarm(_request(prewarm_only=True, registry=registry, signature="sig-a"))
    result = runner.run(_request(prewarm_only=False, registry=registry, signature="sig-b"))

    assert _Agent.constructed == 2
    assert result.profile_timing["resident_rebuild_runtime_signature_changed"] == 1


def test_a_prewarm_of_an_already_resident_root_builds_nothing(stub_runtime):
    """A real turn that got there first is SUCCESS, not a miss — ``acquire``
    hands back the entry and the prewarm must not double-build."""

    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=_Agent)

    runner.run(_request(prewarm_only=False, registry=registry))
    assert _Agent.constructed == 1

    timing = runner.prewarm(_request(prewarm_only=True, registry=registry))

    assert _Agent.constructed == 1
    assert timing["resident_actor_reused"] == 1


# ── (2) parity: the same function, not an equal one ─────────────────────────


@dataclass
class _Persona:
    id: str = "dev"
    display_name: str = "Launcher Dev"
    role: str = "dev"
    skills: tuple[str, ...] = ("harness-dev-delivery",)
    hermes_profile: str = "dev"
    api_mode: str | None = None


@dataclass
class _Instance:
    id: str = "personainst_dev_agent_1"
    persona_id: str = "dev"
    role: str = "dev"
    display_name: str = "Launcher Dev"
    state: str = "idle"
    mode: str = "configured"
    updated_at: str = "2026-08-23T10:00:00Z"


@dataclass
class _Config:
    default_provider: str = "anthropic"
    default_model: str = "opus"


def _parity_resolvers():
    from agent_runtime.chat_turn import MissionChatTurnResolvers

    return MissionChatTurnResolvers(
        consume_queued_skills=lambda **_kw: [],
        required_preload_skills=lambda skills, root_registries=None: [],
        build_preloaded_skills_prompt=lambda names, **_kw: ("", list(names), []),
        load_workspace_agents=lambda _agents_file: None,
        capability_block=lambda _persona, **_kw: {},
        situational_hud=lambda _instance, **_kw: {},
        admission_line=lambda _persona, **_kw: "",
        tool_contract=lambda _persona, **_kw: {"enabled_toolsets": ["search"]},
        permission_state=lambda _persona, **_kw: {"mode": "unbounded"},
        store_root=lambda: "X:/test/root",
        # The turn's prompt-observability writers: required, unused by the context build.
        mission_chat_prompt_observability=lambda **_kw: {},
        prompt_observability_timings_key="timings",
        attach_prompt_observability_turn_results=lambda row, **_kw: row,
        turn_usage_from_result=lambda _result: None,
        persist_prompt_observability_context=lambda _row: None,
        skill_observability_resolver=lambda **_kw: None,
        slim_chat_final_observability=lambda _row: {},
    )


def test_the_prewarms_signature_helper_is_the_builders_own(monkeypatch):
    """The parity gate. ``mission_chat_runtime_signature`` must produce, for the
    turn's inputs, exactly the string ``build_mission_chat_turn_context`` puts on
    the context — because the prewarm calls the former and the turn ships the
    latter, and ``acquire`` compares them for equality.

    *Killing mutation:* give the builder a private signature path again (or
    change one folded input in only one of the two). *Probed field:* string
    equality of the two digests.
    """

    from agent_runtime.chat_turn import build_mission_chat_turn_context, mission_chat_runtime_signature

    resolvers = _parity_resolvers()
    shared = dict(
        persona=_Persona(),
        instance=_Instance(),
        config=_Config(),
        session_id="chat-root-1",
        session_model_config={},
        model_selection={"effective_provider": "anthropic", "effective_model": "opus"},
        surface_prompt="",
    )

    context = build_mission_chat_turn_context(
        native_history=[],
        max_seconds=240.0,
        relay_deadline_epoch=None,
        relay_chain=(),
        min_relay_seconds=45.0,
        agents_file=None,
        resolvers=resolvers,
        **shared,
    )
    direct = mission_chat_runtime_signature(
        workspace_agents_receipt=None, resolvers=resolvers, **shared
    )

    assert direct == context.runtime_signature


def _live_chat_root(persona_id: str = "dev") -> tuple[str, object, object]:
    """A real persona instance bound to a real, durable chat root.

    Through the production seams — ``bind_chat`` and
    ``ensure_persona_chat_session`` — because the whole subject here is whether
    the prewarm reads the SAME state the send path reads.
    """

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import (
        default_persona_session_db,
        ensure_persona_chat_session,
    )

    # A bind on the agent's bare id is refused (agent_not_placed): bind a named placement.
    instance = bind_chat(PersonaInstanceStore(),
        persona_id=persona_id,
        persona_instance_id=f"personainst_{persona_id}_agent_1",
        session_id=f"persona_chat_personainst_{persona_id}_agent_1_warm",
    )
    session_db = default_persona_session_db()
    ensure_persona_chat_session(
        session_db=session_db,
        session_id=instance.default_chat_session_id,
        persona_id=persona_id,
        title="warm",
        required=True,
    )
    # h-turn1-conn: the instance as the send path reads it -- after its
    # ``ensure_for_personas`` re-stamps the canonical row's ``display_name``.
    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas

    store = PersonaInstanceStore()
    _ensure_hidden_copies(store, ensure_persisted_personas(load_agent_runtime_config()))
    instance = store.get(instance.id)
    return instance.default_chat_session_id, instance, session_db


def test_the_assembled_request_carries_the_signature_the_turn_would_ship(
    persisted_persona_samples, bundled_persona_profiles
):
    """END TO END, against real stores: the digest the prewarm hands ``acquire``
    is byte-identical to the one ``build_mission_chat_turn_context`` puts on the
    turn context for that same chat.

    This is the gate the whole stage rests on. Every other test here can pass
    with a prewarm that warms an actor the first turn throws away; only this one
    catches that, and it catches it through the real persona resolution, the real
    instance model-override fold, the real chat-scoped model cascade, the real
    config load and the real chat-lane bundle.

    *Killing mutation:* change any single input the prewarm reproduces — resolve
    the persona without ``apply_instance_model_overrides``, pass a fabricated
    ``workspace_agents_receipt``, key on the native tip instead of the root.
    *Probed field:* string equality of the two digests.
    """

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.chat_turn import build_mission_chat_turn_context
    from agent_runtime.vocabulary import apply_instance_model_overrides
    from agent_runtime.chats import (
        persona_chat_native_history,
        persona_chat_native_tip,
        chat_session_model_config,
    )
    from agent_runtime.chats.sessions.persona_chat_session import (
        chat_model_override_from_config,
    )
    from agent_runtime.agents.profiles.profile_model import effective_model_payload
    from agent_runtime.agents import persona_by_id

    root, instance, session_db = _live_chat_root()

    request, _runner = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())

    cfg = load_agent_runtime_config()
    persona = apply_instance_model_overrides(persona_by_id(cfg, "dev"), instance)
    session_model_config = chat_session_model_config(session_db, root)
    context = build_mission_chat_turn_context(
        resolvers=chat_turn_resolvers(),
        persona=persona,
        instance=instance,
        config=cfg,
        session_id=root,
        native_history=persona_chat_native_history(
            session_db, persona_chat_native_tip(session_db, root)
        ),
        model_selection=effective_model_payload(
            persona=persona,
            config=cfg,
            override=chat_model_override_from_config(session_model_config),
            instance=instance,
        ),
        session_model_config=session_model_config,
        max_seconds=240.0,
        relay_deadline_epoch=None,
        relay_chain=(),
        min_relay_seconds=45.0,
        agents_file=None,
        surface_prompt="",
    )

    assert request.persona_chat_runtime_signature == context.runtime_signature
    # ...and the per-component map it was folded from rides along, so the FIRST
    # real turn's refusal (a workspace-bound chat's, say) names the component
    # that moved instead of only reporting that the composite did. An entry
    # seeded with no map can answer nothing about the prewarm-vs-turn half of
    # the diff — which is exactly the half the 2026-08-23T19:03Z receipt needed.
    assert (
        request.persona_chat_runtime_signature_components
        == context.runtime_signature_digests
    )
    # h-turn1 A3: the system message the prewarm builds the first turn's prompt
    # from is the one that turn passes (``persona_runtime.mission_chat_reply``):
    # the turn adopts the prewarmed prompt only on a byte-equal message.
    from agent_runtime.agents import mission_chat_surface_message

    assert request.system_message == mission_chat_surface_message(
        persona, "", workspace_agents_content=context.workspace_agents_content
    )


def test_prewarm_then_two_turns_REUSE_across_an_ambient_config_reresolve(
    persisted_persona_samples, bundled_persona_profiles, tmp_path, monkeypatch
):
    """The whole point of the lane, end to end, against real stores: warm once,
    then take two turns and build NOTHING.

    The second turn re-resolves its config the way the live serve does — while
    something else in the process has ``HERMES_HOME`` pointed at another profile.
    That is not a hypothetical: ``persona_profile_context`` rewrites the variable
    process-globally and the readiness walk behind every snapshot build enters it
    per persona, on another thread, every few seconds. The 2026-08-23T21:38:29Z
    receipt (``resident_signature_diff … components=relevant_config_revision``,
    then again at 21:39:07 / 21:39:19 / 21:40:36 / 21:40:40) is what that did to
    one neko chat: five turns, five rebuilds, one component every time.

    *Killing mutation:* fold the loaded config document back into the key.
    *Probed field:* ``reused`` on both acquires, and the construction count.
    """

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.chat_turn import build_mission_chat_turn_context
    from agent_runtime.vocabulary import apply_instance_model_overrides
    from agent_runtime.chats import PersonaChatRuntimeRegistry
    from agent_runtime.chats import (
        persona_chat_native_history,
        persona_chat_native_revision,
        persona_chat_native_tip,
        chat_session_model_config,
    )
    from agent_runtime.chats.sessions.persona_chat_session import (
        chat_model_override_from_config,
    )
    from agent_runtime.agents.profiles.profile_model import effective_model_payload
    from agent_runtime.agents import persona_by_id

    root, instance, session_db = _live_chat_root()
    request, _runner = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())
    revision = persona_chat_native_revision(session_db, root)

    def _turn_signature(cfg):
        persona = apply_instance_model_overrides(persona_by_id(cfg, "dev"), instance)
        session_model_config = chat_session_model_config(session_db, root)
        return build_mission_chat_turn_context(
            resolvers=chat_turn_resolvers(),
            persona=persona,
            instance=instance,
            config=cfg,
            session_id=root,
            native_history=persona_chat_native_history(
                session_db, persona_chat_native_tip(session_db, root)
            ),
            model_selection=effective_model_payload(
                persona=persona,
                config=cfg,
                override=chat_model_override_from_config(session_model_config),
                instance=instance,
            ),
            session_model_config=session_model_config,
            max_seconds=240.0,
            relay_deadline_epoch=None,
            relay_chain=(),
            min_relay_seconds=45.0,
            agents_file=None,
            surface_prompt="",
        ).runtime_signature

    # Turn 1: an ordinary load, exactly as the send path does it.
    turn_cfg = load_agent_runtime_config()
    first = _turn_signature(turn_cfg)

    # Turn 2: the SAME chat, but its config was resolved while the process was
    # pointed at another profile home. Only the LOAD is taken under the flip —
    # that is the live shape, where a background readiness walk holds the binding
    # for the width of one resolve.
    #
    # The walked document keeps the runtime model DEFAULTS and changes
    # everything else. That is not a convenience: the defaults feed the model
    # cascade, which the key states as ``provider`` / ``model`` / ``api_mode``,
    # and a chat whose effective model really changed SHOULD rebuild. What must
    # not rebuild it is the rest of the document.
    defaults = "\n".join(
        f"  {key}: {value}"
        for key, value in (
            ("default_provider", turn_cfg.default_provider),
            ("default_model", turn_cfg.default_model),
            ("default_api_mode", turn_cfg.default_api_mode),
        )
        if value
    )
    walked_home = tmp_path / "profiles" / "walked"
    walked_home.mkdir(parents=True)
    (walked_home / "config.yaml").write_text(
        "agent_runtime:\n"
        f"{defaults}\n"
        "  mission_chat:\n    default_max_seconds: 900\n"
        "  personas:\n    walked_only:\n      display_name: Walked\n",
        encoding="utf-8",
    )
    with monkeypatch.context() as walk:
        walk.setenv("HERMES_HOME", str(walked_home))
        ambient_cfg = load_agent_runtime_config()
    assert ambient_cfg != turn_cfg, (
        "the flip must really have produced a different config document"
    )
    second = _turn_signature(ambient_cfg)

    assert request.persona_chat_runtime_signature == first == second

    registry = PersonaChatRuntimeRegistry()
    built: list[str] = []

    def _acquire(signature):
        return registry.acquire(
            root_session_id=root,
            active_session_id=root,
            signature=signature,
            revision=revision,
            factory=lambda: built.append("actor") or "actor",
            signature_components=request.persona_chat_runtime_signature_components,
        )

    _acquire(request.persona_chat_runtime_signature)  # the prewarm's entry
    _entry, reused_first, reason_first, _diff = _acquire(first)
    _entry, reused_second, reason_second, _diff = _acquire(second)

    assert (reused_first, reason_first) == (True, None)
    assert (reused_second, reason_second) == (True, None)
    assert built == ["actor"], "a turn rebuilt an actor the prewarm already made"


def test_a_workspace_bound_chats_first_turn_NAMES_the_workspace_as_the_cause(
    persisted_persona_samples, bundled_persona_profiles
):
    """The prewarm's one honest blind spot, now self-reporting.

    ``--agents-file`` is the operator's client-side selection and the prewarm
    cannot know it, so a workspace-bound chat's first turn rebuilds. That was
    already written down; what the live 19:03 receipts could not say is whether
    a given rebuild WAS this documented case or a defect. Now the turn record
    carries ``resident_rebuild_component_workspace_agents`` and says which.
    """

    from agent_runtime.chat_turn import mission_chat_runtime_signature_components, mission_chat_runtime_signature_digests
    from agent_runtime.chats.sessions.persona_chat_continuity.runtime_registry import (
        _signature_component_diff,
    )

    root, instance, session_db = _live_chat_root(persona_id="dev")
    request, _runner = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.vocabulary import apply_instance_model_overrides
    from agent_runtime.chats import (
        chat_session_model_config,
    )
    from agent_runtime.chats.sessions.persona_chat_session import (
        chat_model_override_from_config,
    )
    from agent_runtime.agents.profiles.profile_model import effective_model_payload
    from agent_runtime.agents import persona_by_id

    cfg = load_agent_runtime_config()
    persona = apply_instance_model_overrides(persona_by_id(cfg, "dev"), instance)
    session_model_config = chat_session_model_config(session_db, root)
    turn = mission_chat_runtime_signature_digests(
        mission_chat_runtime_signature_components(
            resolvers=chat_turn_resolvers(),
            persona=persona,
            instance=instance,
            config=cfg,
            session_id=root,
            session_model_config=session_model_config,
            model_selection=effective_model_payload(
                persona=persona,
                config=cfg,
                override=chat_model_override_from_config(session_model_config),
                instance=instance,
            ),
            workspace_agents_receipt={
                "path": "X:/workspace/AGENTS.md",
                "included": True,
                "status": "loaded",
                "sha256": "ABCD",
                "bytes": 4,
            },
            surface_prompt="",
        )
    )

    assert _signature_component_diff(
        request.persona_chat_runtime_signature_components, turn
    ) == ("workspace_agents",)


def test_the_assembled_request_keys_acquire_on_the_root_the_tip_and_the_revision(
    persisted_persona_samples, bundled_persona_profiles
):
    """``acquire`` compares three things, not one: a stale ``active_session_id``
    or ``revision`` is a REBUILD, so all three must come from the send path's own
    helpers."""

    from agent_runtime.chats import (
        persona_chat_native_revision,
        persona_chat_native_tip,
    )

    root, _instance, session_db = _live_chat_root()

    request, _runner = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())

    assert request.prewarm_only is True
    assert request.root_chat_session_id == root
    assert request.session_id == persona_chat_native_tip(session_db, root)
    assert request.persona_chat_native_revision == persona_chat_native_revision(
        session_db, root
    )
    # The lane's identity, not a turn's: no callbacks, no user message.
    assert request.progress_callback is None
    assert request.stream_callback is None
    assert request.agent_ready_callback is None
    assert request.user_message == ""


def test_the_assembly_folds_the_instance_model_override_into_the_persona(
    persisted_persona_samples, bundled_persona_profiles
):
    """The send path folds the instance tier BEFORE it resolves anything else.
    Folding it anywhere but there keys the actor on a persona nobody runs —
    which is one ``set-model`` away from a permanent rebuild.

    Probed on ``api_mode`` and ``skills``: those reach the request and the
    signature ONLY through the folded persona. ``provider``/``model`` would be a
    weak probe, because the model cascade reads the instance a second time and
    would produce the right answer with the fold removed.
    """

    from agent_runtime.agents import PersonaInstanceStore

    root, instance, _session_db = _live_chat_root()
    instance.api_mode = "chat_completions"
    instance.provider = "openai-codex"
    instance.model = "gpt-5.6-luna"
    instance.skill_overrides = ["harness-continuity"]
    PersonaInstanceStore().update(instance)

    request, _runner = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())

    assert request.api_mode == "chat_completions"
    assert (request.provider, request.model) == ("openai-codex", "gpt-5.6-luna")


def test_a_chat_override_onto_another_provider_warms_on_that_providers_api_mode(
    persisted_persona_samples, bundled_persona_profiles
):
    """RT-CONV-MODEL-SELECT-STALE-API-MODE: the instance tier is Anthropic, the chat picked
    ``openai-codex``. The warmed actor must speak Responses — an actor built on the instance's
    ``anthropic_messages`` POSTs ``…/codex/v1/messages`` and every turn on it is a 403."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats.sessions.persona_chat_session import persist_chat_model_override

    root, instance, session_db = _live_chat_root()
    instance.provider, instance.model, instance.api_mode = "anthropic", "claude-opus-5-5", "anthropic_messages"
    PersonaInstanceStore().update(instance)
    persist_chat_model_override(session_db=session_db, session_id=root, override={
        "schema_version": 1, "provider": "openai-codex", "model": "gpt-6-sol", "source": "operator",
        "scope": "mission_control_chat_session"})

    request, _runner = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())

    assert (request.provider, request.model) == ("openai-codex", "gpt-6-sol")
    assert request.api_mode == "codex_responses"


def test_the_signature_tracks_an_instance_model_override(
    persisted_persona_samples, bundled_persona_profiles
):
    """A real ``set-model`` must rotate the reuse key — that is the property the
    identity allowlist was rebuilt to preserve — and the prewarm must rotate it
    the SAME way, or an override leaves the operator on a prewarmed actor built
    for the previous model."""

    from agent_runtime.agents import PersonaInstanceStore

    root, instance, _session_db = _live_chat_root()
    before, _ = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())

    instance.api_mode = "chat_completions"
    instance.model = "gpt-5.6-luna"
    instance.provider = "openai-codex"
    PersonaInstanceStore().update(instance)
    after, _ = chat_actor_first_turn_request.prepare_first_turn_request(root, None, chat_turn_resolvers())

    assert (
        before.persona_chat_runtime_signature != after.persona_chat_runtime_signature
    )


# ── (3) a prewarm runs no turn ──────────────────────────────────────────────


def test_the_prewarm_runs_no_conversation_and_no_agent_ready(stub_runtime):
    """Construction and registration, then stop. A prewarm that ran the turn
    would send the operator a reply to a message they never wrote."""

    registry = PersonaChatRuntimeRegistry()
    ready_calls: list[object] = []
    runner = ProfileAgentRunner(agent_factory=_Agent)

    runner.prewarm(
        _request(
            prewarm_only=True,
            registry=registry,
            agent_ready_callback=lambda agent: ready_calls.append(agent),
        )
    )

    entry = registry._entries["chat_root_1"]
    assert entry.agent.conversations == 0
    assert ready_calls == []

    result = runner.run(
        _request(
            prewarm_only=False,
            registry=registry,
            agent_ready_callback=lambda agent: ready_calls.append(agent),
        )
    )
    assert result.profile_timing["resident_actor_reused"] == 1
    assert _Agent.constructed == 1
    assert ready_calls == [entry.agent]
    assert entry.agent.conversations == 1


def test_prewarm_refuses_a_request_that_is_not_marked_prewarm_only(stub_runtime):
    """One entry point, one flag. A plain turn request reaching ``prewarm``
    would run ``_execute_agent_run`` to completion — a whole provider turn with
    nobody listening."""

    runner = ProfileAgentRunner(agent_factory=_Agent)

    with pytest.raises(ProfileRunnerError):
        runner.prewarm(_request(prewarm_only=False, registry=PersonaChatRuntimeRegistry()))

    assert _Agent.constructed == 0


def test_a_prewarmed_actor_is_handed_over_with_no_turn_local_handles(stub_runtime):
    """A warm actor has ONE state, whether it was warmed by a completed turn or
    by a prewarm — otherwise the first real turn inherits prewarm-shaped
    callbacks nobody rebinds."""

    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=_Agent)

    runner.prewarm(_request(prewarm_only=True, registry=registry))

    entry = registry._entries["chat_root_1"]
    assert entry.agent.status_callback is None
    assert entry.agent.tool_start_callback is None
    assert entry.agent.clarify_callback is None

    def answer(question):
        return "new answer"

    ready_calls = []
    result = runner.run(
        _request(
            prewarm_only=False,
            registry=registry,
            clarify_callback=answer,
            agent_ready_callback=lambda agent: ready_calls.append(
                (agent, agent.clarify_callback)
            ),
        )
    )
    assert result.profile_timing["resident_actor_reused"] == 1
    assert _Agent.constructed == 1
    assert ready_calls == [(entry.agent, answer)]
    assert entry.agent.clarify_callback is None


# ── (4) yielding to real work ───────────────────────────────────────────────


def test_the_run_gauge_is_zero_outside_a_run_and_nonzero_inside(stub_runtime):
    """The gauge the yield rule reads. Nothing else in the harness can answer
    "is a turn in flight" before that turn reaches the workdir lock."""

    observed: list[int] = []

    class _Peeking(_Agent):
        def run_conversation(self, *args, **kwargs):
            observed.append(agent_runs_in_flight())
            return super().run_conversation(*args, **kwargs)

    assert agent_runs_in_flight() == 0
    ProfileAgentRunner(agent_factory=_Peeking).run(
        _request(prewarm_only=False, registry=None, root_chat_session_id="chat_root_turn")
    )

    assert observed == [1]
    assert agent_runs_in_flight() == 0, "the gauge must not leak past the run"


def test_a_prewarm_stands_down_while_a_real_turn_is_in_flight(stub_runtime, monkeypatch):
    """The contention rule, driven by a genuinely concurrent run rather than a
    patched gauge: the prewarm is called from INSIDE a live turn's conversation.

    *Killing mutation:* drop the ``agent_runs_in_flight`` guard. *Probed field:*
    the returned outcome token — with the guard gone the call proceeds into the
    scope stack and returns a warm/skip token from further down, and (on the
    real lane) blocks on ``WORKDIR_LOCK`` behind the very turn it was meant to
    speed up.
    """

    registry = PersonaChatRuntimeRegistry()
    monkeypatch.setattr(
        prewarm_module,
        "prepare_first_turn_request",
        lambda root, instance, resolvers=None: pytest.fail(
            "the prewarm assembled a request while a turn was running"
        ),
    )
    patch_where_bound(
        monkeypatch, persona_chat_continuity, "persona_chat_runtime_registry", lambda: registry
    )
    outcomes: list[str] = []

    class _Reentrant(_Agent):
        def run_conversation(self, *args, **kwargs):
            outcomes.append(prewarm_chat_actor("chat_root_other", resolvers=chat_turn_resolvers()))
            return super().run_conversation(*args, **kwargs)

    ProfileAgentRunner(agent_factory=_Reentrant).run(
        _request(prewarm_only=False, registry=None, root_chat_session_id="chat_root_turn")
    )

    assert outcomes == [OUTCOME_SKIPPED_TURN_ACTIVE]


# ── (4b) Stage 7: yielding to an ADMITTED turn, not only a running one ──────
#
# CP-2. §0.2's chat-open prewarm ran ``elapsed_ms=5750`` across the WHOLE of
# turn 1's pre-admit span — for the very root the operator was typing into.
# Both yield reads below take ``chat_turns_admitted() or agent_runs_in_flight()``
# so that window is visible; Stage 6 built the counter and left the decision
# alone, and these are the two sites that now decide on it.
#
# The ruling, recorded because it is what these tests are shaped by:
# ``turn_activity``'s process-wide count is the SOLE admission authority and it
# already covers the same-root case. When any turn is admitted the prewarm
# stands down — including the prewarm for that turn's own root, which is the
# no-op §0.2 named (that turn would build this exact actor itself and instead
# finds it). No second per-root admission map is minted here.


def test_admitted_same_root_skips_before_prepare(stub_runtime, monkeypatch):
    """The first yield site, through the production body.

    *Killing mutation:* drop ``chat_turns_admitted`` from the first check.
    *Probed field:* ``prepare_first_turn_request`` is never entered and no construction span is
    recorded — a refusal that constructed nothing must bill nothing, or the
    count Stage 7's eviction question turns on is poisoned by zero-cost
    stand-downs.
    """

    from agent_runtime.chat_turn import turn_activity

    registry = PersonaChatRuntimeRegistry()
    patch_where_bound(
        monkeypatch, persona_chat_continuity, "persona_chat_runtime_registry", lambda: registry
    )
    monkeypatch.setattr(
        prewarm_module,
        "prepare_first_turn_request",
        lambda root, instance, resolvers=None: pytest.fail(
            "the prewarm assembled a request while a turn was admitted"
        ),
    )

    chat_actor_construction_spans.reset_construction_spans_for_tests()
    try:
        assert agent_runs_in_flight() == 0, "the control: no RUN is in flight"

        # Same root as the admitted turn — §0.2's actual case.
        with turn_activity.admitted_turn():
            assert (
                prewarm_chat_actor("chat_root_admitted", resolvers=chat_turn_resolvers()) == OUTCOME_SKIPPED_TURN_ACTIVE
            )
            # Another root, same process: the count is process-wide because the
            # GIL is process-wide. Standing down here is the ruling, not a gap.
            assert prewarm_chat_actor("chat_root_other", resolvers=chat_turn_resolvers()) == OUTCOME_SKIPPED_TURN_ACTIVE

        assert chat_actor_construction_spans.overlapping_constructions(start=0.0, end=10**9) is None, (
            "a stand-down before ``prepare_first_turn_request`` must not open a construction span"
        )
    finally:
        chat_actor_construction_spans.reset_construction_spans_for_tests()

    # The running-only control: Stage 5's behaviour is preserved unchanged, and
    # the admitted counter is back to zero so it cannot be what refused.
    assert turn_activity.chat_turns_admitted() == 0
    patch_where_bound(monkeypatch, workdir, "agent_runs_in_flight", lambda: 1)
    assert prewarm_chat_actor("chat_root_admitted", resolvers=chat_turn_resolvers()) == OUTCOME_SKIPPED_TURN_ACTIVE


def test_admission_during_prepare_skips_before_construction(stub_runtime, monkeypatch):
    """The second yield site — the widest part of the window.

    ``prepare_first_turn_request`` reads SessionDB, resolves the lane bundle and composes the
    runtime signature; a turn that arrived meanwhile is now exactly where the
    construction would collide with it. The re-read must catch that and refuse
    BEFORE ``runner.prewarm``.

    *Killing mutation:* remove the second check, or leave it reading only
    ``agent_runs_in_flight``. *Probed field:* ``runner.prewarm`` is never
    called. The preparation span stays honestly recorded — ``prepare_first_turn_request`` really
    did run and really did cost something, and Stage 6's span opens past the
    first yield precisely so that truth survives.
    """

    from agent_runtime.chat_turn import turn_activity

    registry = PersonaChatRuntimeRegistry()
    patch_where_bound(
        monkeypatch, persona_chat_continuity, "persona_chat_runtime_registry", lambda: registry
    )

    admission: list = []

    class _Runner:
        def prewarm(self, request):  # pragma: no cover - unreachable is the point
            pytest.fail(
                "an actor was constructed for a turn that admitted during prepare_first_turn_request"
            )

    def _prepare_then_a_turn_arrives(root, instance, resolvers=None):
        # The race, made deterministic: admission opens partway through the
        # preparation, exactly as an operator's message does.
        window = turn_activity.admitted_turn()
        window.__enter__()
        admission.append(window)
        return object(), _Runner()

    monkeypatch.setattr(prewarm_module, "prepare_first_turn_request", _prepare_then_a_turn_arrives)

    chat_actor_construction_spans.reset_construction_spans_for_tests()
    try:
        assert agent_runs_in_flight() == 0, "the control: no RUN is in flight"
        outcome = prewarm_chat_actor("chat_root_racing", resolvers=chat_turn_resolvers())
        assert outcome == OUTCOME_SKIPPED_TURN_ACTIVE

        spans = chat_actor_construction_spans.overlapping_constructions(start=0.0, end=10**9)
        assert spans, (
            "``prepare_first_turn_request`` ran and cost real time — the preparation span is the "
            "honest record of it and must not vanish because the yield fired"
        )
    finally:
        for window in admission:
            window.__exit__(None, None, None)
        chat_actor_construction_spans.reset_construction_spans_for_tests()

    assert turn_activity.chat_turns_admitted() == 0


# ── (5) inert without a registry ────────────────────────────────────────────


def test_every_hook_is_a_no_op_when_the_registry_is_off(monkeypatch):
    """``initialize_persona_chat_runtime_registry(enabled=False)`` leaves the
    registry ``None``, which is the state of every CLI one-shot. No thread, no
    queue entry, no work."""

    from agent_runtime.chats import (
        initialize_persona_chat_runtime_registry,
    )

    initialize_persona_chat_runtime_registry(enabled=False)
    before = prewarm_module._ACTORS.worker

    assert request_chat_actor_prewarm("chat_root_1") == OUTCOME_REGISTRY_OFF
    assert prewarm_chat_actor("chat_root_1", resolvers=chat_turn_resolvers()) == OUTCOME_REGISTRY_OFF
    assert prewarm_chat_actors_on_boot() == {
        "candidates": 0,
        "queued": 0,
        "skipped": 0,
    }
    assert prewarm_module._ACTORS.worker is before, "no worker thread was started"
    assert before is None or not before.pending()


def test_a_queued_root_is_not_queued_twice(monkeypatch):
    """The chat-open hook fires on every open gesture; the queue must not grow
    with the gestures."""

    registry = PersonaChatRuntimeRegistry()
    patch_where_bound(
        monkeypatch, persona_chat_continuity, "persona_chat_runtime_registry", lambda: registry
    )
    prewarm_module._ACTORS.adopt(chat_turn_resolvers())  # a worker, not started: the queue holds

    assert request_chat_actor_prewarm("chat_root_1") == "started"
    assert request_chat_actor_prewarm("chat_root_1") == "already_running"
    assert request_chat_actor_prewarm("") == OUTCOME_SKIPPED_NO_CHAT_ROOT


# ── (6) the boot pass: cap, order, kill switch ──────────────────────────────


def _instances(*rows):
    return [_Instance(id=f"i{n}", updated_at=stamp) for n, stamp in enumerate(rows)]


def _home_store(monkeypatch, rows, *, home="neko_supervisor", ready=()):
    """Instances as ``(persona_id, updated_at, root)``; Home's agent and ready chats faked."""

    class _Store:
        def list_all(self):
            out = []
            for persona_id, stamp, root in rows:
                instance = _Instance(id=f"i_{root}", persona_id=persona_id, updated_at=stamp)
                instance.default_chat_session_id = root
                out.append(instance)
            return out

    from agent_runtime.chats import home_next_chat

    patch_where_bound(monkeypatch, persona_assignments, "PersonaInstanceStore", _Store)
    monkeypatch.setattr(chat_actor_boot_pass, "_home_agent_id", lambda: home)
    monkeypatch.setattr(
        home_next_chat, "ready_session_ids_for", lambda pid: list(ready) if pid == home else []
    )


def test_the_boot_pass_warms_only_homes_agent(monkeypatch):
    """Owner 2026-11-24: boot readies ONLY Home's agent; every other chat loads on demand.
    With no ready chat, Home's agent's most recent chat is the one candidate."""

    _home_store(monkeypatch, [
        ("dev", "2026-08-23T13:00:00Z", "root_dev_newest"),
        ("neko_supervisor", "2026-08-23T09:00:00Z", "root_neko_old"),
        ("neko_supervisor", "2026-08-23T12:00:00Z", "root_neko_new"),
        ("qa", "2026-08-23T14:00:00Z", "root_qa"),
    ])

    assert _boot_candidates() == ["root_neko_new"]


def test_the_boot_pass_warms_homes_ready_chat_first(monkeypatch):
    """Home's ready chat is where the next first message lands, so it beats any recent chat."""

    _home_store(
        monkeypatch,
        [("neko_supervisor", "2026-08-23T12:00:00Z", "root_neko_new")],
        ready=("root_ready",),
    )

    assert _boot_candidates() == ["root_ready"]


def test_no_home_agent_or_no_bound_chat_warms_nothing(monkeypatch):
    """No Home agent, or a Home agent with no bound chat root: nothing is minted or warmed."""

    _home_store(monkeypatch, [("dev", "2026-08-23T12:00:00Z", "root_dev")], home=None)
    assert _boot_candidates() == []
    _home_store(monkeypatch, [("dev", "2026-08-23T12:00:00Z", "root_dev")])
    assert _boot_candidates() == []


def test_the_boot_pass_queues_its_one_candidate_at_boot_priority(monkeypatch):
    registry = PersonaChatRuntimeRegistry()
    patch_where_bound(
        monkeypatch, persona_chat_continuity, "persona_chat_runtime_registry", lambda: registry
    )
    monkeypatch.setattr(chat_actor_boot_pass, "_boot_candidates", lambda: ["root_home"])
    queued: list[tuple[str, int]] = []
    monkeypatch.setattr(
        chat_actor_boot_pass,
        "request_chat_actor_prewarm",
        lambda root, *, priority: queued.append((root, priority)) or "started",
    )

    assert prewarm_chat_actors_on_boot() == {"candidates": 1, "queued": 1, "skipped": 0}
    assert queued == [("root_home", prewarm_module.PRIORITY_BOOT)]


def test_the_boot_pass_walks_no_roster_without_a_registry(monkeypatch):
    """``hot_sessions_enabled`` is the ONLY switch, so it has to gate the pass
    before any work — not merely refuse to store the result.

    Pinned as its own fact because this lane deliberately has no
    ``prewarm_on_boot`` key (see ``PersonaChatConfig``): if the registry check
    stops gating the pass, nothing else will.
    """

    from agent_runtime.chats import (
        initialize_persona_chat_runtime_registry,
    )

    initialize_persona_chat_runtime_registry(enabled=False)
    monkeypatch.setattr(
        chat_actor_boot_pass,
        "_boot_candidates",
        lambda: pytest.fail("the roster was walked with hot sessions off"),
    )

    assert prewarm_chat_actors_on_boot()["queued"] == 0


def test_the_persona_chat_config_carries_no_prewarm_knob():
    """A decision, pinned so it is re-taken rather than drifted into: every
    field of this dataclass is projected onto the read-model wire
    (``core.runtime_config.persona_chat.*``), so a new key is a cross-stack
    golden landing — regenerate the stream fixtures, mirror the bytes into the
    Launcher, update both manifests. Adding one here without that ceremony reds
    ``test_stream_contract_fixture``; adding one WITH it is a contract change
    that deserves its own landing.
    """

    from agent_runtime.runtime_config import PersonaChatConfig

    assert set(PersonaChatConfig.__dataclass_fields__) == {
        "hot_sessions_enabled",
        "max_hot_sessions",
        "idle_ttl_seconds",
    }


# ── (7) the receipts ────────────────────────────────────────────────────────


def test_the_worker_logs_one_outcome_line_per_item(monkeypatch, caplog):
    """The per-entry receipt. A pass line with only totals cannot answer "which
    chat took four seconds", and the whole claim of this module is a race
    against the operator's first message."""

    monkeypatch.setattr(
        prewarm_module, "prewarm_chat_actor", lambda root, **_kw: OUTCOME_WARMED
    )
    worker = prewarm_module._ACTORS.adopt(chat_turn_resolvers())
    registry = PersonaChatRuntimeRegistry()
    patch_where_bound(
        monkeypatch, persona_chat_continuity, "persona_chat_runtime_registry", lambda: registry
    )

    request_chat_actor_prewarm("chat_root_1")
    with caplog.at_level("INFO", logger=prewarm_module.__name__):
        worker.start()
        assert worker.join(10), "the worker did not finish the item"

    line = next(
        record.getMessage()
        for record in caplog.records
        if "persona_chat_actor_prewarm root=" in record.getMessage()
    )
    assert "root=chat_root_1" in line
    assert f"outcome={OUTCOME_WARMED}" in line
    assert "elapsed_ms=" in line


def test_the_receipt_formats_name_only_ids_timings_and_outcomes():
    """Format-pinned, and deliberately narrow: a receipt that grew a display
    name or a resolved toolset would put chat-lane content into the log."""

    assert prewarm_module.CHAT_ACTOR_PREWARM_DONE_RECEIPT == (
        "persona_chat_actor_prewarm root=%s outcome=%s elapsed_ms=%d"
    )
    assert chat_actor_boot_pass.CHAT_ACTOR_PREWARM_PASS_RECEIPT == (
        "persona_chat_actor_prewarm pass candidates=%d queued=%d skipped=%d elapsed_ms=%d"
    )


# ── (8) the chat-open trigger, and the seam it deliberately avoids ──────────


def _prewarm_call_sites() -> set[str]:
    """Which functions in the open-chat sequence queue a chat-actor prewarm.

    A CALL-SITE CENSUS rather than a source-shape assertion about one function:
    the property under test is genuinely "which seams fire this and which do
    not", and both halves of it are regressions with no other witness — a
    missing hook is a silently slow first turn, and a hook on the per-turn seam
    is a background construction racing every live turn for ``WORKDIR_LOCK``.
    """

    import ast
    import pathlib

    from agent_runtime.chats.sessions import open_chat

    tree = ast.parse(pathlib.Path(open_chat.__file__).read_text(encoding="utf-8"))
    sites: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Name)
                and inner.func.id == "_prewarm_chat_actor_for_open"
            ):
                sites.add(node.name)
    return sites


def test_both_open_chat_arms_queue_a_prewarm_and_nothing_else_does():
    """The two operator gestures — open an existing chat, mint a new one — and
    only those. The new-chat arm matters most: a freshly minted root has no turn
    that is not its first."""

    assert _prewarm_call_sites() == {
        "open_persona_chat",
        "_open_new_chat",
    }


def test_the_send_path_seam_never_queues_a_prewarm():
    """``bind_chat`` is re-entered by EVERY mission-chat
    turn (``_cmd_mission_chat_message`` calls it before the lease). A prewarm
    hooked there would construct an agent in the background against every live
    turn — the exact contention the yield rule exists to avoid, arriving from
    the one place the yield rule cannot help, because the turn that would be
    displaced is the one that queued it."""

    import pathlib

    from agent_runtime.agents import persona_assignments as assignments

    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(pathlib.Path(assignments.__file__).parent.glob("*.py"))
    )
    assert "actor_prewarm" not in source
    assert "_cmd_mission_chat_message" not in _prewarm_call_sites()


def test_the_open_chat_helper_can_never_fail_an_open(monkeypatch):
    """Best effort by contract: an operator's chat must open even when the warm
    cannot be queued at all."""

    from agent_runtime.chats.sessions.open_chat import _prewarm_chat_actor_for_open

    seen: list[str] = []
    monkeypatch.setattr(
        prewarm_module, "request_chat_actor_prewarm", lambda root, **_kw: seen.append(root)
    )
    _prewarm_chat_actor_for_open("chat_root_1")
    assert seen == ["chat_root_1"]

    def _boom(_root, **_kw):
        raise RuntimeError("the queue is on fire")

    monkeypatch.setattr(prewarm_module, "request_chat_actor_prewarm", _boom)
    _prewarm_chat_actor_for_open("chat_root_1")  # must not raise


# ── (9) the serve boot ordering ─────────────────────────────────────────────


def test_the_actor_prewarm_runs_last_on_the_one_prewarm_thread():
    """Behind the provider warmup whose SDK import every construction would
    otherwise pay itself.

    *Killing mutation:* reorder the step tuple. *Probed field:* the recorder's
    order, which the loop cannot reorder back.
    """

    from agent_runtime.serve_process import serve_loop

    order: list[str] = []
    done = threading.Event()

    def _actor():
        order.append("actor")
        done.set()

    serve_loop(
        iter(['{"id":"1","op":"shutdown"}']),
        io.StringIO(),
        dispatch=lambda argv: 0,
        provider_prewarm=lambda: order.append("provider"),
        actor_prewarm=_actor,
    )

    assert done.wait(10)
    assert order == ["provider", "actor"]


def test_the_loop_starts_the_thread_for_an_actor_prewarm_alone():
    """The step is injected on the same contract as the other two, so a caller
    that wants ONLY it must still get a thread."""

    from agent_runtime.serve_process import serve_loop

    fired = threading.Event()

    serve_loop(
        iter(['{"id":"1","op":"shutdown"}']),
        io.StringIO(),
        dispatch=lambda argv: 0,
        actor_prewarm=fired.set,
    )

    assert fired.wait(10)


# ── h-turn1 A3/A4: the first turn's prompt and connection move to the prewarm ─


class _PromptAgent(_Agent):
    """An ``_Agent`` whose conversation runs upstream's REAL
    ``_restore_or_build_system_prompt`` exactly as ``build_turn_context`` calls
    it (only when no prompt is cached), and which counts its prompt builds.
    Anything else upstream's function reaches for is a ``MagicMock``."""

    builds = 0

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._cached_system_prompt = None
        self._session_db = None
        self._use_prompt_caching = False
        self._persist_disabled = True
        self.platform = "cli"
        self.tools = []
        self.enabled_toolsets = self.disabled_toolsets = None

    def __getattr__(self, name):
        import sys
        from unittest.mock import MagicMock

        if name.startswith("__"):
            raise AttributeError(name)
        # The chat's turn engine (``tui_gateway``) reads what an agent has with defaults (session info,
        # usage): to it, this fake has only what it set. The mocks are for upstream's prompt build.
        frame = sys._getframe(1)
        while frame is not None:
            if "/tui_gateway/" in frame.f_code.co_filename.replace("\\", "/"):
                raise AttributeError(name)
            frame = frame.f_back
        value = MagicMock(name=name)
        object.__setattr__(self, name, value)
        return value

    def _build_system_prompt(self, system_message=None):
        type(self).builds += 1
        return f"PROMPT<{system_message}>\nModel: {self.model}\nProvider: {self.provider}"

    def run_conversation(self, user_message, system_message=None, task_id=None, **kw):
        from agent.conversation_loop import _restore_or_build_system_prompt

        if self._cached_system_prompt is None:
            _restore_or_build_system_prompt(self, system_message, kw.get("conversation_history") or [])
        return super().run_conversation(user_message, system_message, task_id, **kw)


@pytest.fixture
def prompt_agent():
    _PromptAgent.builds = 0
    yield _PromptAgent
    _PromptAgent.builds = 0


def test_the_first_turn_after_a_prewarm_adopts_the_prompt_it_built(stub_runtime, prompt_agent):
    """A3: ``profile_conversation_system_prompt_build_ms`` is absent on turn 1, as on turn 2.

    *Killing mutation:* drop ``stash_prewarmed_system_prompt`` from the prewarm
    branch of ``OperatorTurn.run`` (or the seam in ``conversation_loop``):
    the turn builds again and carries the build key.
    """

    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=prompt_agent)
    timing = runner.prewarm(_request(prewarm_only=True, registry=registry, system_message="SURFACE"))
    assert prompt_agent.builds == 1
    assert timing["prewarm_system_prompt_build_ms"] >= 0

    result = runner.run(_request(prewarm_only=False, registry=registry, system_message="SURFACE"))

    assert result.profile_timing["resident_actor_reused"] == 1
    assert prompt_agent.builds == 1, "the first turn rebuilt the prompt the prewarm built"
    assert "profile_conversation_system_prompt_build_ms" not in result.profile_timing
    assert "profile_conversation_system_prompt_prewarmed_ms" in result.profile_timing


def test_a_first_turn_with_another_system_message_builds_its_own(stub_runtime, prompt_agent, caplog):
    """A3 negative: a prompt built from other inputs is never adopted."""

    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=prompt_agent)
    runner.prewarm(_request(prewarm_only=True, registry=registry, system_message="SURFACE"))
    with caplog.at_level("INFO"):
        result = runner.run(_request(prewarm_only=False, registry=registry, system_message="OTHER"))

    assert prompt_agent.builds == 2
    assert "profile_conversation_system_prompt_build_ms" in result.profile_timing
    assert any("reason=system_message_changed" in r.getMessage() for r in caplog.records)


class _CountingTransport:
    """An httpx transport that counts what it is asked to send."""

    def __init__(self):
        self.requests = []

    def __call__(self, request):
        import httpx

        self.requests.append((request.method, str(request.url), dict(request.headers)))
        return httpx.Response(404, request=request)


def _client_agent_factory(transport):
    import httpx

    class _ClientAgent(_Agent):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.base_url = "https://provider.example.test/v1"
            self.client = type("C", (), {})()
            self.client._client = httpx.Client(transport=httpx.MockTransport(transport))

    return _ClientAgent


def test_a_prewarm_opens_the_provider_connection_through_the_actors_own_client(stub_runtime, caplog):
    """A4: the prewarm sends ONE body-free, credential-free HEAD through the
    transport the turn will use, and the turn itself re-opens nothing for it.

    *Killing mutation:* drop ``preopen_provider_connection`` from
    ``ProfileAgentRunner.prewarm`` -> zero requests, no ``prewarm_connect_ms``.
    """

    transport = _CountingTransport()
    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=_client_agent_factory(transport))
    with caplog.at_level("INFO"):
        timing = runner.prewarm(_request(prewarm_only=True, registry=registry))

    from agent_runtime.provider_connections.preconnect import PRECONNECT_CONNECTIONS

    # h-turn1-conn: one HEAD per connection turn 1 needs (its request and its title upgrade).
    assert [(m, u) for m, u, _ in transport.requests] == [("HEAD", "https://provider.example.test/v1")] * PRECONNECT_CONNECTIONS
    assert "authorization" not in {k.lower() for k in transport.requests[0][2]}
    assert timing["prewarm_connect_ms"] >= 0
    assert any("persona_chat_actor_prewarm_connect host=provider.example.test status=404" in r.getMessage()
               for r in caplog.records)

    result = runner.run(_request(prewarm_only=False, registry=registry))
    assert result.profile_timing["resident_actor_reused"] == 1
    assert len(transport.requests) == PRECONNECT_CONNECTIONS, "a real turn never pre-opens"


def test_a_loopback_provider_is_never_pre_opened(stub_runtime):
    from agent_runtime.provider_connections.preconnect import preopen_provider_connection

    transport = _CountingTransport()
    agent = _client_agent_factory(transport)()
    agent.base_url = "http://127.0.0.1:8080/v1"
    timing = {}
    assert preopen_provider_connection(agent, timing) == "skipped_loopback"
    assert transport.requests == [] and "prewarm_connect_ms" not in timing


# ── h-turn1-tail: the pre-opened connection is the one turn 1 rides ─────────


class _EdgeStream:
    """One fake socket behind a real httpcore pool. The edge in front of the
    provider answers a request WITHOUT the client's identity the way
    ``chatgpt.com``'s did on 2026-10-05 (``403``, ``Connection: close``), and
    one WITH it the way the origin does (keep-alive)."""

    def __init__(self):
        self._in = b""
        self._out = b""

    def write(self, buffer, timeout=None):
        self._in += buffer
        while b"\r\n\r\n" in self._in:
            head, _, rest = self._in.partition(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n")
            headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
            length = int(headers.get("content-length") or 0)
            if len(rest) < length:
                return
            self._in = rest[length:]
            if "originator" not in headers:
                self._out += b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
            else:
                self._out += b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n"

    def read(self, max_bytes, timeout=None):
        chunk, self._out = self._out[:max_bytes], self._out[max_bytes:]
        return chunk

    def close(self):
        pass

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        return self

    def get_extra_info(self, info):
        return None


class _Edge:
    """An httpcore network backend that counts the connections a pool opens."""

    def __init__(self):
        self.connects = 0

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self.connects += 1
        return _EdgeStream()

    def sleep(self, seconds):
        pass


_IDENTITY = {"User-Agent": "HermesAgent/test", "originator": "hermes-agent", "ChatGPT-Account-ID": "acct"}


def _pooled_agent_factory(transport):
    """An actor whose client and whose turn's per-request client share ONE pool,
    as ``build_keepalive_http_client``'s process-shared transport makes them."""

    import httpx

    class _PooledAgent(_Agent):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.base_url = "https://provider.example.test/v1"
            self._client_kwargs = {"api_key": "secret", "default_headers": dict(_IDENTITY)}
            self.client = type("C", (), {})()
            self.client._client = httpx.Client(transport=transport)

        def run_conversation(self, user_message, system_message=None, task_id=None, **kw):
            # ``codex_stream_request``: a fresh client per request over the shared transport.
            with httpx.Client(transport=transport, headers=_IDENTITY) as request_client:
                request_client.post(self.base_url + "/responses", content=b"{}").close()
            return super().run_conversation(user_message, system_message, task_id, **kw)

    return _PooledAgent


def test_a_prewarmed_actors_first_turn_opens_no_connection(stub_runtime, caplog):
    """A connection the prewarm opened is the one turn 1 rides: no connect past the pre-opened ones.

    *Killing mutation:* send the pre-connect without the actor's identity headers
    (``headers=_identity_headers(agent)`` -> no headers): the edge answers
    ``Connection: close``, the pool drops the socket, turn 1 connects again -> 3.
    """

    import httpx

    edge = _Edge()
    transport = httpx.HTTPTransport()
    transport._pool._network_backend = edge
    registry = PersonaChatRuntimeRegistry()
    runner = ProfileAgentRunner(agent_factory=_pooled_agent_factory(transport))
    with caplog.at_level("INFO"):
        runner.prewarm(_request(prewarm_only=True, registry=registry))
    from agent_runtime.provider_connections.preconnect import PRECONNECT_CONNECTIONS

    assert edge.connects == PRECONNECT_CONNECTIONS

    result = runner.run(_request(prewarm_only=False, registry=registry))

    assert result.profile_timing["resident_actor_reused"] == 1
    assert edge.connects == PRECONNECT_CONNECTIONS, "turn 1 opened its own connection beside the pre-opened ones"
    assert any(f"status=404 kept={PRECONNECT_CONNECTIONS}" in r.getMessage() for r in caplog.records)


def test_the_pre_connect_carries_identity_and_never_a_credential():
    from agent_runtime.provider_connections.preconnect import preopen_provider_connection

    transport = _CountingTransport()
    agent = _client_agent_factory(transport)()
    agent._client_kwargs = {"api_key": "secret", "default_headers": dict(_IDENTITY, Authorization="Bearer x")}
    preopen_provider_connection(agent, {})

    assert transport.requests
    for _, _, headers in transport.requests:
        sent = {k.lower(): v for k, v in headers.items()}
        assert sent["user-agent"] == "HermesAgent/test" and sent["originator"] == "hermes-agent"
        assert "authorization" not in sent and "chatgpt-account-id" not in sent
        assert "secret" not in str(sent)


def test_one_prepare_resolves_the_turn_workspace_once(
    persisted_persona_samples, bundled_persona_profiles, monkeypatch
):
    """build-1011-C2: ``prepare_first_turn_request`` loaded the slot context three times (receipt,
    system-message content, primary path) and resolved the workdir separately. One
    ``_turn_workspace`` per prepare now feeds all four."""

    import dataclasses

    loads: list[object] = []
    base = chat_turn_resolvers()
    resolvers = dataclasses.replace(
        base, load_slot_context=lambda instance: loads.append(instance) or base.slot_context(instance)
    )
    root, _instance, _session_db = _live_chat_root()

    chat_actor_first_turn_request.prepare_first_turn_request(root, None, resolvers)

    assert len(loads) == 1, f"the slot context was loaded {len(loads)} times in one prepare"


def _ensure_hidden_copies(store, personas, **_):
    from agent_runtime.agents import is_independent_agent_persona, is_runtime_persona

    for persona in personas:
        if is_runtime_persona(persona) and not is_independent_agent_persona(persona):
            mint_hidden_copy(persona, store=store)
    return store.list_all()
