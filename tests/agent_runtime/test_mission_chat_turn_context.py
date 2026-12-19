"""The mission-chat per-turn context, asserted on its OUTPUT rather than its shape.

``_cmd_mission_chat_message`` lives in ``hermes_cli/harness_parts/persona_commands.py``,
a command part that was ``exec``-loaded into ``harness.py``'s globals until lane
H1. Everything assembled inside it could therefore only ever be guarded by
AST source-shape assertions — "this function calls ``render_capability_block``
and puts the result in a list literal named ``volatile_lines``". Those guards pin
the SHAPE of the code and say nothing about the BYTES the agent receives: a
refactor that kept the shape and broke the output passed, and a refactor that
changed the shape and kept the output failed.

``agent_runtime.chat_turn.engine.mission_chat_turn_context`` extracts the whole assembly into an
importable builder, so these tests replace those guards with the assertions that
actually matter — on the composed context. The CLI body keeps only composition,
and the few AST guards that survive next door pin properties that genuinely live
in ITS source (the typed budget-exhausted payload literals, the
record-at-injection kwarg).
"""

from __future__ import annotations

import os
import types
from dataclasses import dataclass

import pytest

from agent_runtime.prompt_observability.agent_section import prompt_observability_section
from agent_runtime.workspaces import LaneWorkspace
from agent_runtime.chat_turn import TAIL_BUDGET_BYTES, TAIL_CAPABILITY, TAIL_CLARIFY_DISMISSED, TAIL_MCP_ADMISSION, TAIL_TURN_BUDGET, MissionChatTurnResolvers, build_mission_chat_turn_context
from agent_runtime.console import CAPABILITY_HUD_KEY, HUD_FIELDS, render_capability_block, render_situational_hud_block
from agent_runtime.vocabulary import RUNTIME_CONTEXT_DELIVERY_SNAPSHOT, extract_runtime_context_envelope
from agent_runtime.chat_turn import render_turn_budget_line
from agent_runtime.chat_turn import STATUS_EMITTED, STATUS_EMPTY, STATUS_TRUNCATED
from datetime import UTC


# ── fixtures ────────────────────────────────────────────────────────────────


# Dataclasses, not SimpleNamespaces: the runtime signature folds ``asdict``
# revisions of the persona / instance / config, exactly as production does.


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
    id: str = "personainst_dev"
    persona_id: str = "dev"
    role: str = "dev"
    display_name: str = "Launcher Dev"
    goal_id: str | None = None
    current_task_id: str | None = None
    state: str = "idle"
    mode: str = "configured"


@dataclass
class _Config:
    default_provider: str = "anthropic"
    default_model: str = "opus"


def _persona(**overrides):
    return _Persona(**overrides)


def _instance(**overrides):
    return _Instance(**overrides)


_CAPABILITY = {
    "toolsets_dropped": ["file", "terminal"],
    "restorable_via": ["agent_runtime.chat_lane.restore_toolsets.dev"],
    "envelope": {
        "lane": "mission_chat",
        "role": "dev",
        "config_key": "agent_runtime.terminal_envelope.grants.dev.mission_chat",
        "granted": ["git_push"],
        "refused_grantable": ["destructive_git"],
        "refused_hard_floor": ["credential_read"],
    },
}

_HUD = {
    "preview": True,
    "scope": {"realm": "default", "workspace": "alpha"},
    "lane": {"display_name": "Launcher Dev", "persona_instance_id": "personainst_dev"},
    "steering": {"steered_by": [], "steers": []},
}


def _resolvers(**overrides) -> MissionChatTurnResolvers:
    """Every impure seam faked, so the builder runs with no runtime root.

    That this is POSSIBLE is the point of the extraction: the same assembly
    inside the CLI body needed a live store, a skill catalog and a
    profile home before a single assertion could be made about it.
    """

    base = dict(
        consume_queued_skills=lambda **_kw: ["queued-skill"],
        required_preload_skills=lambda skills, root_registries=None: ["harness-dev-delivery"],
        build_preloaded_skills_prompt=lambda names, **_kw: (
            "SKILL BODY for " + ",".join(names),
            list(names),
            [],
        ),
        load_workspace_agents=lambda _agents_file: None,
        capability_block=lambda _persona, **_kw: dict(_CAPABILITY),
        situational_hud=lambda _instance, **_kw: {
            **_HUD,
            "turn_budget": _kw["turn_budget"],
            CAPABILITY_HUD_KEY: _kw["capability"],
        },
        admission_line=lambda _persona, **_kw: "- MCP: launcher_qa (not admitted).",
        tool_contract=lambda _persona, **_kw: {"enabled_toolsets": ["search"]},
        permission_state=lambda _persona, **_kw: {"mode": "profile_default"},
        store_root=lambda: "X:/test/root",
        lane_workspace=lambda _instance: LaneWorkspace(id="ws_alpha", name="alpha"),
        # The turn's prompt-observability writers: required, unused by the context build.
        mission_chat_prompt_observability=lambda **_kw: {},
        prompt_observability_timings_key="timings",
        attach_prompt_observability_turn_results=lambda row, **_kw: row,
        turn_usage_from_result=lambda _result: None,
        persist_prompt_observability_context=lambda _row: None,
        skill_observability_resolver=lambda **_kw: None,
        slim_chat_final_observability=lambda _row: {},
    )
    base.update(overrides)
    return MissionChatTurnResolvers(**base)


def _build(**overrides):
    kwargs = dict(
        persona=_persona(),
        instance=_instance(),
        config=_Config(),
        session_id="chat-root-1",
        native_history=[],
        model_selection={"effective_provider": "anthropic", "effective_model": "opus"},
        session_model_config={},
        max_seconds=240.0,
        relay_deadline_epoch=None,
        relay_chain=(),
        min_relay_seconds=45.0,
        agents_file=None,
        surface_prompt="",
        resolvers=_resolvers(),
    )
    kwargs.update(overrides)
    return build_mission_chat_turn_context(**kwargs)


# ── (1) the volatile tail: roster, order, budgets ───────────────────────────


def test_the_tail_carries_the_four_registered_facts_in_roster_order():
    """The roster IS the contract. Each of these must be true for THIS turn, so
    each rides the always-emitted tail rather than the hashed body."""

    context = _build()
    assert [entry.name for entry in context.volatile_tail.entries] == [
        TAIL_TURN_BUDGET,
        TAIL_CAPABILITY,
        TAIL_MCP_ADMISSION,
        # Empty unless the operator dismissed this chat's question (test_clarify_dismiss).
        TAIL_CLARIFY_DISMISSED,
    ]
    assert context.volatile_tail.complete
    assert [entry.status for entry in context.volatile_tail.entries] == [STATUS_EMITTED] * 3 + [STATUS_EMPTY]


def test_the_composed_tail_is_byte_identical_to_the_hand_joined_lines():
    """GOLDEN: this is a structure refactor, not a content change.

    The pre-refactor CLI body built ``"\\n".join(line for line in [budget,
    capability, admission] if line)``. Composing the same renderers through the
    budgeted roster must produce exactly those bytes for a representative
    persona — otherwise the extraction quietly changed what the model reads.
    """

    context = _build()
    legacy = "\n".join(
        line
        for line in (
            render_turn_budget_line(context.wall_budget),
            render_capability_block(context.capability),
            "- MCP: launcher_qa (not admitted).",
        )
        if line
    )
    assert context.volatile_tail.content == legacy


def test_each_contributor_owns_its_own_budget_so_none_can_crowd_out_another():
    """Per-contributor rather than one global cap, on purpose: a widened
    capability policy must not be able to silence the countdown."""

    assert set(TAIL_BUDGET_BYTES) == {TAIL_TURN_BUDGET, TAIL_CAPABILITY, TAIL_MCP_ADMISSION, TAIL_CLARIFY_DISMISSED}
    assert all(value > 0 for value in TAIL_BUDGET_BYTES.values())

    context = _build(
        resolvers=_resolvers(
            admission_line=lambda _persona, **_kw: "- MCP: " + ("server, " * 2000)
        )
    )
    statuses = {entry.name: entry.status for entry in context.volatile_tail.entries}
    assert statuses[TAIL_MCP_ADMISSION] == STATUS_TRUNCATED
    # The over-budget contributor did not cost the others a byte.
    assert statuses[TAIL_TURN_BUDGET] == STATUS_EMITTED
    assert statuses[TAIL_CAPABILITY] == STATUS_EMITTED
    assert render_turn_budget_line(context.wall_budget) in context.volatile_tail.content
    # ...and the shortfall is visible in band AND as a typed row.
    assert "TRUNCATED" in context.volatile_tail.content
    assert [row["name"] for row in (item.row() for item in context.volatile_tail.shortfalls)] == [
        TAIL_MCP_ADMISSION
    ]


def test_a_lane_with_nothing_to_report_pays_no_line():
    """Honest silence. An unbounded turn drops nothing and an ungoverned lane
    refuses nothing, so neither should cost the model a bullet."""

    context = _build(
        resolvers=_resolvers(
            capability_block=lambda _persona, **_kw: {},
            admission_line=lambda _persona, **_kw: "",
        )
    )
    assert context.volatile_tail.content == render_turn_budget_line(context.wall_budget)
    statuses = {entry.name: entry.status for entry in context.volatile_tail.entries}
    assert statuses[TAIL_CAPABILITY] == STATUS_EMPTY
    assert statuses[TAIL_MCP_ADMISSION] == STATUS_EMPTY


# ── (2) pinned semantics ────────────────────────────────────────────────────


def test_the_mcp_admission_line_stays_a_separate_voice_from_the_capability_block():
    """Deliberate non-merge, pinned so nobody "tidies" it.

    MCP denials resolve at a different lifecycle point (execution-time
    degradations reach the agent through ``agent.steer``, after this envelope is
    sealed) and are gated on the admission kill switch. Folding them into the
    capability account would give one fact two voices, which is how an agent
    learns to discount both. Two contributors, two budgets, two failure modes.
    """

    context = _build()
    names = [entry.name for entry in context.volatile_tail.entries]
    assert TAIL_CAPABILITY in names and TAIL_MCP_ADMISSION in names

    # A capability fault must not blank the MCP line, and vice versa.
    only_mcp = _build(resolvers=_resolvers(capability_block=lambda _p, **_k: {}))
    assert "- MCP: launcher_qa (not admitted)." in only_mcp.volatile_tail.content
    only_cap = _build(resolvers=_resolvers(admission_line=lambda _p, **_k: ""))
    assert "Dropped on this lane" in only_cap.volatile_tail.content


def test_an_admission_line_fault_never_fails_the_turn():
    """A context line decorates a turn; it must never be able to end one."""

    def _boom(_persona, **_kw):
        raise RuntimeError("admission resolution exploded")

    context = _build(resolvers=_resolvers(admission_line=_boom))
    assert context.volatile_tail.entries[-1].status == STATUS_EMPTY
    assert render_turn_budget_line(context.wall_budget) in context.volatile_tail.content


def test_wall_budget_and_capability_ride_the_tail_and_the_hud_but_never_the_body():
    """The delivery contract, end to end.

    Both facts land on the HUD dict (so the operator's CONTEXT peek shows the
    SAME account the agent was told) AND on the tail (so the agent sees them on
    every delivery) — and never in the hashed body, which a cached ``unchanged``
    stub would serve stale and an ``unavailable`` delivery would drop entirely.
    """

    context = _build()

    assert "turn_budget" in context.situational_hud
    assert CAPABILITY_HUD_KEY in context.situational_hud
    assert {field.key for field in HUD_FIELDS if field.volatile} == {"turn_budget", CAPABILITY_HUD_KEY}

    body = context.situational_hud_body()
    assert "Wall budget" not in body
    assert "Dropped on this lane" not in body
    assert "Terminal envelope" not in body

    assert "Wall budget" in context.volatile_tail.content
    assert "Dropped on this lane" in context.volatile_tail.content


@pytest.mark.parametrize(
    "delivery", ["snapshot", "unchanged", "unavailable"]
)
def test_the_tail_is_emitted_on_every_delivery(delivery):
    """Including ``unavailable``, which drops the HUD body entirely — a
    capability fact that vanished with it would leave the agent believing it
    still has what this turn took away."""

    context = _build()
    object.__setattr__(context, "situational_hud_delivery", delivery)
    if delivery == "unavailable":
        object.__setattr__(context, "situational_hud_revision", "hud_unavailable")

    envelope = context.runtime_context_envelope(context_id="ctx_test")
    assert f'delivery="{delivery}"' in envelope
    assert "Wall budget" in envelope
    assert "Dropped on this lane" in envelope


def test_the_envelope_is_well_formed_and_strippable_by_the_projection():
    """The transcript projection strips this envelope from the operator's
    displayed text; a malformed one leaks the whole HUD into the chat log."""

    context = _build()
    envelope = context.runtime_context_envelope(context_id="ctx_abc123")
    remainder, metadata = extract_runtime_context_envelope(f"hello\n\n{envelope}")
    assert remainder == "hello"
    assert metadata == {
        "context_id": "ctx_abc123",
        "revision": context.situational_hud_revision,
        "delivery": RUNTIME_CONTEXT_DELIVERY_SNAPSHOT,
    }


def test_the_body_the_envelope_carries_is_the_rendered_stable_hud():
    context = _build()
    assert context.situational_hud_body() == render_situational_hud_block(
        context.situational_hud
    )


# ── (3) the rest of the assembly ────────────────────────────────────────────


def test_the_skill_preload_is_consumed_once_and_delivered_inside_its_envelope():
    """Consuming the queue is a real mutation: a second consume would silently
    swallow an operator's queued skill. And the preload must travel wrapped, so
    the persisted native row is projection-safe by construction."""

    consumed: list[str] = []

    def _consume(*, persona_id, session_id):
        consumed.append(f"{persona_id}:{session_id}")
        return ["queued-skill"]

    context = _build(resolvers=_resolvers(consume_queued_skills=_consume))

    assert consumed == ["dev:chat-root-1"]
    assert context.skills.queued == ("queued-skill",)
    assert context.skills.required == ("harness-dev-delivery",)
    # Required first, then queued — the order the preload builder is given.
    assert context.skills.loaded == ("harness-dev-delivery", "queued-skill")
    assert context.skill_preload_prompt.startswith("<skill_preload skills=")
    assert context.skill_preload_prompt.endswith("</skill_preload>")
    assert context.skills.delivery == "snapshot"
    assert context.skills.revision.startswith("skills_")


def test_a_skill_preload_fault_degrades_the_turn_but_never_fails_it():
    def _boom(_names, **_kw):
        raise RuntimeError("skill catalog unavailable")

    context = _build(resolvers=_resolvers(build_preloaded_skills_prompt=_boom))
    assert context.skill_preload_prompt == ""
    assert context.skills.loaded == ()
    assert set(context.skills.missing) == {"harness-dev-delivery", "queued-skill"}


def test_the_workspace_pointer_is_only_set_when_the_file_actually_loaded():
    """G6: only a file that LOADED points at a real workspace root. An invalid,
    missing or oversized selection must not ground the turn somewhere it never
    read — and its preview must never enter the runtime signature."""

    loaded = types.SimpleNamespace(
        content="# AGENTS",
        receipt={"included": True, "path": "X:/repo/AGENTS.md", "preview": "# AGENTS"},
    )
    context = _build(resolvers=_resolvers(load_workspace_agents=lambda _f: loaded))
    assert context.workspace_agents_content == "# AGENTS"
    assert context.workspace_agents_path == "X:/repo/AGENTS.md"
    assert "preview" not in context.workspace_agents_receipt

    rejected = types.SimpleNamespace(
        content=None, receipt={"included": False, "path": "X:/repo/AGENTS.md"}
    )
    context = _build(resolvers=_resolvers(load_workspace_agents=lambda _f: rejected))
    assert context.workspace_agents_content is None
    assert context.workspace_agents_path is None

    context = _build()
    assert context.workspace_agents is None
    assert context.workspace_agents_receipt is None
    assert context.workspace_agents_path is None


def test_the_runtime_signature_changes_with_every_reuse_relevant_input():
    """A resident actor is reusable only while every prompt/provider/tool input
    is identical, so each of these must move the signature."""

    baseline = _build().runtime_signature
    assert len(baseline) == 64

    assert _build().runtime_signature == baseline  # deterministic

    assert _build(session_id="other-root").runtime_signature != baseline
    assert (
        _build(
            model_selection={"effective_provider": "anthropic", "effective_model": "sonnet"}
        ).runtime_signature
        != baseline
    )
    assert _build(surface_prompt="extra").runtime_signature != baseline
    assert (
        _build(
            resolvers=_resolvers(tool_contract=lambda _p, **_k: {"enabled_toolsets": []})
        ).runtime_signature
        != baseline
    )
    assert (
        _build(
            resolvers=_resolvers(permission_state=lambda _p, **_k: {"mode": "unbounded"})
        ).runtime_signature
        != baseline
    )
    assert (
        _build(resolvers=_resolvers(store_root=lambda: "X:/other")).runtime_signature
        != baseline
    )


def _live_records():
    """The REAL persona / instance dataclasses, not this file's fixtures.

    The churn these tests are about lives in fields the fixtures do not
    declare — ``state``, ``updated_at``, ``last_heartbeat_at``,
    ``skill_manifest_hash`` — so a fixture-shaped record could not reproduce it.
    """

    from agent_runtime.vocabulary import AgentPersona, PersonaInstance
    from agent_runtime.vocabulary import WorkerSessionState

    persona = AgentPersona(
        id="dev",
        display_name="Launcher Dev",
        role="dev",
        model=None,
        provider=None,
        api_mode="codex_responses",
        system_prompt_path="personas/dev/system.md",
        hermes_profile="dev",
    )
    instance = PersonaInstance(
        id="personainst_dev",
        persona_id="dev",
        role="dev",
        display_name="Launcher Dev",
        profile_id="dev",
        runtime_root="X:/test/root",
        state=WorkerSessionState.IDLE,
    )
    return persona, instance


def test_the_reuse_key_survives_a_turn_of_row_liveness():
    """The 2026-08-23T14:45:14Z defect, pinned.

    With ``persona_chat.hot_sessions`` finally on, the SECOND message of one
    neko chat — 45 seconds after the first, no persona / config / permission
    change between them — recorded ``resident_rebuild_runtime_signature_changed``
    and ``resident_actor_reused=0``. ``_runtime_signature`` hashed the whole
    persona-instance ROW, and a chat turn WRITES that row: ``state`` flips across
    the turn, ``updated_at`` / ``last_heartbeat_at`` are stamped on every save,
    and the mission-chat handler writes ``skill_manifest_hash`` back at the end
    of each turn. So the reuse key could never match twice and hot sessions
    bought exactly nothing.

    Everything mutated below is what one ordinary turn does to the row.
    """

    from datetime import datetime, timedelta, timezone

    from agent_runtime.vocabulary import WorkerSessionState

    persona, instance = _live_records()
    instance.state = WorkerSessionState.RUNNING
    instance.updated_at = datetime(2026, 8, 23, 14, 44, tzinfo=UTC)
    instance.last_heartbeat_at = instance.updated_at
    instance.skill_manifest_hash = "manifest-turn-1"
    instance.active_run_id = "run_turn_1"
    instance.token_budget_used = 17_633
    before = _build(persona=persona, instance=instance).runtime_signature

    # ...one turn later.
    instance.state = WorkerSessionState.IDLE
    instance.updated_at = instance.updated_at + timedelta(seconds=45)
    instance.last_heartbeat_at = instance.updated_at
    instance.skill_manifest_hash = "manifest-turn-2"
    instance.active_run_id = "run_turn_2"
    instance.token_budget_used = 21_004
    persona.readiness = {"readiness": "ready", "checked_at": "2026-08-23T14:45:14Z"}
    after = _build(persona=persona, instance=instance).runtime_signature

    assert after == before, (
        "row liveness moved the resident-actor reuse key; hot sessions cannot "
        "reuse an actor across two turns of one chat"
    )


def test_the_reuse_key_still_moves_for_a_real_instance_edit():
    """The other half, and the reason the fix is an ALLOWLIST: an instance-level
    ``set-model`` writes model / provider / api_mode / reasoning_effort and their
    ``issued_at`` together, and every one of them changes what a constructed
    actor IS. A denylist that only excluded the fields we happened to notice
    would keep passing this test while quietly re-admitting the next
    per-turn-stamped field anyone adds."""

    persona, instance = _live_records()
    baseline = _build(persona=persona, instance=instance).runtime_signature

    for field, value in (
        ("model", "gpt-5.6-luna"),
        ("provider", "openai-codex"),
        ("api_mode", "chat_completions"),
        ("reasoning_effort", "high"),
        ("skill_overrides", ["harness-dev-delivery"]),
        ("display_name", "Launcher Dev (2)"),
        ("profile_id", "qa"),
    ):
        _persona_copy, edited = _live_records()
        setattr(edited, field, value)
        assert (
            _build(persona=persona, instance=edited).runtime_signature != baseline
        ), f"an instance {field} change no longer rotates the reuse key"

    for field, value in (
        ("skills", ["harness-qa-verdict"]),
        ("hermes_profile", "qa"),
        ("required_mcp_servers", ["launcher_qa"]),
        ("model", "gpt-5.6-luna"),
        ("include_profile_memory", True),
    ):
        edited_persona, _instance_copy = _live_records()
        setattr(edited_persona, field, value)
        assert (
            _build(persona=edited_persona, instance=instance).runtime_signature
            != baseline
        ), f"a persona {field} change no longer rotates the reuse key"


def test_the_signature_never_embeds_prompt_or_config_text():
    """Config objects are HASHED before inclusion so the signature cannot become
    an observability channel for prompt/config text."""

    persona = _persona(display_name="SECRET-NAME")
    signature = _build(persona=persona, surface_prompt="SECRET-PROMPT").runtime_signature
    assert "SECRET" not in signature
    assert set(signature) <= set("0123456789abcdef")


def test_a_relay_hop_inherits_the_shared_chain_deadline():
    """The TARGET's tail must show the SHARED remaining budget — that is how a
    supervisor learns what window a dispatch actually has instead of briefing 50
    minutes of work into a 9-minute hop (live incident 2026-07-26)."""

    import time

    deadline = time.time() + 120.0
    context = _build(
        max_seconds=3600.0,
        relay_deadline_epoch=deadline,
        relay_chain=("neko", "dev"),
    )
    assert context.wall_budget.shared is True
    assert context.wall_budget.deadline_epoch == deadline
    assert context.wall_budget.total_seconds <= 3600.0
    assert "shared with every agent on this relay chain" in context.volatile_tail.content
    assert context.situational_hud["turn_budget"]["shared"] is True


def test_a_turn_with_no_stated_budget_and_no_chain_deadline_has_no_wall_clock():
    """RT-CHAT-TURN-FOUR-MINUTE-CLOCK: no budget object, so the agent is told of no clock and the
    HUD carries no ``turn_budget`` block; an inherited chain deadline still bounds the hop."""

    import time

    context = _build(max_seconds=None)
    assert context.wall_budget is None
    assert "Wall budget" not in context.volatile_tail.content
    assert not context.situational_hud.get("turn_budget")

    hop = _build(max_seconds=None, relay_deadline_epoch=time.time() + 120.0, relay_chain=("neko", "dev"))
    assert hop.wall_budget is not None and hop.wall_budget.shared is True
    assert "Wall budget" in hop.volatile_tail.content


def _resolver_default_source(name: str) -> str:
    """The default resolver ``name`` as written ON DISK, looked up by NAME.

    Deliberately NOT ``inspect.getsource(DEFAULT_RESOLVERS.<field>)``. That call
    fuses two readings taken at DIFFERENT times: ``co_firstlineno``, frozen when
    the module was imported at collection, and the file's text, read from disk at
    assertion time. Anything that rewrites ``mission_chat_turn_resolvers.py``
    in between — another agent's edit landing during a ten-minute suite run, an
    editor save, a checkout — shifts the line numbers, and ``getsource`` then
    returns a DIFFERENT function's body with no error at all. That is why this
    assertion could pass in a two-second isolated run and fail in the full suite:
    the failure tracked the length of the run, not the binding under test.

    Parsing the file once and locating the definition by name reads a single
    consistent snapshot, so it cannot desynchronize. Same remedy, for the same
    class of full-suite-only fault, as ``test_runtime_root_request_ordering.py``'s
    ``_function_def`` and ``test_terminal_envelope_grants.py``'s
    ``_upstream_receipt_writer_source``.
    """

    import ast
    from pathlib import Path

    from agent_runtime.chat_turn import mission_chat_turn_resolvers

    text = Path(mission_chat_turn_resolvers.__file__).read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(text, node) or ""
    raise AssertionError(f"{name} not found in {mission_chat_turn_resolvers.__file__}")


def _called_names(source: str) -> set[str]:
    """Names this source actually CALLS — not names it merely mentions.

    A comment or a docstring naming an authority is not a call to it, and the
    substring check this replaced could not tell the two apart. That mattered
    the moment the defaults grew a doctrine comment naming the authority they
    reach THROUGH the bundle: the guard would have passed on the prose.
    """

    import ast

    calls: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        name = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
        if name:
            calls.add(name)
    return calls


def test_the_turn_context_carries_the_workspace_the_turn_resolved():
    """Resolved once, for THIS instance, and handed on as a value: the context
    record is stamped from it (``chat_turn_commit/run.py``)."""

    asked = []

    def resolve(instance):
        asked.append(instance)
        return LaneWorkspace(id="ws_a", name="Alpha")

    instance = _instance()
    context = _build(instance=instance, resolvers=_resolvers(lane_workspace=resolve))

    assert context.lane_workspace == LaneWorkspace(id="ws_a", name="Alpha")
    assert asked == [instance]


def test_a_lane_workspace_resolver_that_answers_nothing_is_no_workspace():
    context = _build(resolvers=_resolvers(lane_workspace=lambda _instance: None))

    assert context.lane_workspace == LaneWorkspace()


def test_the_default_resolvers_bind_the_canonical_authorities():
    """No parallel implementations: the defaults are the SAME functions the turn
    itself would have called inline.

    Five of them now reach their authority THROUGH
    ``agent_runtime.chat_tools.chat_lane_bundle``, which resolves the whole chat-lane
    visibility once per turn instead of letting each caller walk
    ``permission_options_for_chat`` → ``all_registered_toolsets`` → the registry
    probe sweep on its own. That is an indirection, not a second
    implementation — so the guard follows it and asserts the authority is
    called at the far end of it.
    """

    import inspect

    from agent_runtime.chat_turn import mission_chat_turn_resolvers
    from agent_runtime.prompt_observability import chat_turn_resolvers
    from agent_runtime import console as runtime_hud
    from agent_runtime.chat_tools import chat_lane_bundle
    from agent_runtime.prompt_observability import load_workspace_agents_context
    from agent_runtime.skills import consume_skills_for_next_turn

    #: field -> (authority called, whether it is reached through the bundle)
    sources = {
        "consume_queued_skills": (consume_skills_for_next_turn.__name__, False),
        "load_workspace_agents": (load_workspace_agents_context.__name__, False),
        "situational_hud": (runtime_hud.situational_hud_for_instance.__name__, False),
        "lane_workspace": (runtime_hud.lane_workspace_for_instance.__name__, False),
        "capability_block": ("capability_block_for_persona", True),
        "admission_line": ("mission_chat_admission_line", True),
        "permission_state": ("permission_state_for_chat", True),
        "tool_contract": ("_enabled_toolsets_for_chat", True),
    }
    bundle_calls = _called_names(inspect.getsource(chat_lane_bundle))
    composed = chat_turn_resolvers()
    for field, (authority, via_bundle) in sources.items():
        bound = getattr(composed, field)
        if field == "load_workspace_agents":
            # handed in by the composer: there is no module default to compare with
            assert bound is load_workspace_agents_context
            continue
        # Assert the BINDING first, which the old source-only check never did: a
        # wrapper or replacement left on the field is caught here, instead of
        # ``getsource`` quietly following it and reporting on the wrapper's body.
        assert bound is getattr(mission_chat_turn_resolvers, f"_default_{field}"), (
            f"{field} is no longer bound to the module's own default"
        )
        called = _called_names(_resolver_default_source(bound.__name__))
        if via_bundle:
            assert "chat_lane_bundle" in called, (
                f"{field} no longer resolves through the one per-turn bundle"
            )
            assert authority in bundle_calls, f"the bundle no longer calls {authority}"
        else:
            assert authority in called, f"{field} no longer calls {authority}"


# -- (7) which component moved: the 2026-08-23T19:03Z diagnosis --------------
#
# The receipt this section answers to. Serve running with hot sessions on and
# the Stage 2 boot prewarm live; the prewarm warmed this exact chat root at
# 19:03:01Z (``outcome=warmed elapsed_ms=469``); THREE consecutive turns of that
# one root at 19:03:10 / 19:03:23 / 19:03:40 each recorded
# ``resident_rebuild_runtime_signature_changed`` and ``resident_actor_reused=0``.
# Construction was cheap on those turns (10-15 ms, warm TTLs) so nothing looked
# broken -- but reuse NEVER happened, which is exactly the cost the prewarm and
# hot sessions exist to remove, unpaid.
#
# The composite key could only say "something moved". These tests drive the REAL
# builder twice across a real turn's worth of change and assert on the
# per-COMPONENT digests, which is the grain the diagnosis actually needs.


def _digests(**overrides):
    return _build(**overrides).runtime_signature_digests


def _moved(before, after):
    missing = object()
    return {
        name
        for name in set(before) | set(after)
        if before.get(name, missing) != after.get(name, missing)
    }


def test_the_signature_is_folded_from_the_components_it_publishes():
    """One composition, two folds. If the digests were taken from a SECOND
    composition they could name a component the key was never built from -- and
    a receipt that names the wrong input is worse than none."""

    from agent_runtime.chat_turn import mission_chat_runtime_signature_components, mission_chat_runtime_signature_digests, mission_chat_runtime_signature_from_components

    context = _build()
    components = mission_chat_runtime_signature_components(
        persona=_persona(),
        instance=_instance(),
        config=_Config(),
        session_id="chat-root-1",
        session_model_config={},
        model_selection={"effective_provider": "anthropic", "effective_model": "opus"},
        workspace_agents_receipt=None,
        surface_prompt="",
        resolvers=_resolvers(),
    )
    assert context.runtime_signature == mission_chat_runtime_signature_from_components(
        components
    )
    assert context.runtime_signature_digests == mission_chat_runtime_signature_digests(
        components
    )
    # EVERY component the key was folded from is named. A digest map that
    # silently omits one leaves a whole input able to move the composite while
    # the diff reports nothing moved — which is the receipt gap this stage
    # exists to close, reintroduced one component at a time.
    assert set(context.runtime_signature_digests) == set(components)


def test_two_consecutive_turn_builds_of_one_chat_move_no_component(tmp_path):
    """THE diagnosis, run through the real builder: same chat, one turn between.

    Everything an ordinary turn does happens between the two builds -- a native
    history row is appended, the instance is restamped and has its
    ``skill_manifest_hash`` written back, a goal is steered onto it, and the
    operator's workspace ``AGENTS.md`` is re-read from disk through the REAL
    loader (the suspect nobody had checked: does its receipt embed an mtime that
    moves?). The caller's ``surface_prompt`` and ``model_selection`` are the
    values the live launcher sent on both turns -- the 19:03 rows recorded an
    EMPTY surface prompt and byte-identical model selection.

    Not one of those may move a signature component. A single name in this diff
    is a chat that can never reuse its actor.
    """

    from datetime import datetime, timedelta, timezone

    from agent_runtime.prompt_observability import load_workspace_agents_context
    from agent_runtime.vocabulary import WorkerSessionState

    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text("# Workspace\nBuild the launcher.\n", encoding="utf-8")

    persona, instance = _live_records()
    instance.state = WorkerSessionState.RUNNING
    instance.updated_at = datetime(2026, 8, 23, 19, 3, 10, tzinfo=UTC)
    instance.last_heartbeat_at = instance.updated_at
    instance.skill_manifest_hash = "manifest-turn-1"

    resolvers = _resolvers(load_workspace_agents=load_workspace_agents_context)
    common = dict(
        persona=persona,
        config=_Config(),
        session_id="chat-root-1",
        session_model_config={
            "source": "agent_runtime_persona_chat",
            "persona_instance_id": "personainst_dev",
            "model": "opus",
        },
        model_selection={"effective_provider": "anthropic", "effective_model": "opus"},
        agents_file=str(agents_file),
        surface_prompt="",
        resolvers=resolvers,
    )
    first = _build(instance=instance, native_history=[], **common)
    # The workspace receipt is really in the key -- otherwise this test would
    # pass by never having loaded the file it claims to guard.
    assert first.workspace_agents_receipt
    before = first.runtime_signature_digests

    # ...one turn happens.
    instance.state = WorkerSessionState.IDLE
    instance.updated_at = instance.updated_at + timedelta(seconds=13)
    instance.last_heartbeat_at = instance.updated_at
    instance.skill_manifest_hash = "manifest-turn-2"
    instance.current_chat_goal = "Land the resident-actor fix"
    instance.token_budget_used = 21004
    history = [
        {"role": "user", "content": "status?"},
        {"role": "assistant", "content": "landing it."},
    ]

    after = _digests(instance=instance, native_history=history, **common)
    assert _moved(before, after) == set(), (
        "a turn of this chat moved the resident-actor reuse key; hot sessions "
        "and the boot prewarm buy nothing for it"
    )


def test_a_registry_shaped_permission_answer_does_not_rotate_the_key():
    """The convicted component, pinned.

    ``permission_state_for_chat`` is the OPERATOR's spelled-out answer, and under
    the shipped default permission mode (``unbounded``) its ``blocked_tools``
    list is resolved over EVERY tool registered in the process. In a warm
    multi-persona ``harness serve`` that set moves whenever anything registers or
    deregisters -- another persona's MCP admission, a profile bootstrap's plugin
    pass. None of it changes what THIS chat's actor is: the agent factory is
    called with ``enabled_toolsets`` / ``blocked_tool_names``, which the key
    already carries verbatim as ``tool_contract``.
    """

    state = {
        "mode": "unbounded",
        "source": "runtime_default",
        "expired": False,
        "workdir": None,
        "repo_scope": None,
        "can_mutate_files": True,
        "can_run_terminal": True,
        "expires_at": None,
        "turns_remaining": None,
        "blocked_tools": [{"name": "kanban_task", "reason": "registry_hygiene"}],
    }
    before = _digests(
        resolvers=_resolvers(permission_state=lambda _p, **_kw: dict(state))
    )

    churned = {
        **state,
        "blocked_tools": [
            {"name": "kanban_task", "reason": "registry_hygiene"},
            {"name": "feishu_send", "reason": "registry_hygiene"},
        ],
        "turns_remaining": 4,
        "expires_at": "2026-08-23T20:00:00Z",
    }
    after = _digests(
        resolvers=_resolvers(permission_state=lambda _p, **_kw: dict(churned))
    )
    assert _moved(before, after) == set()


def test_a_real_permission_decision_still_rotates_the_key():
    """The other half. Mode, its provenance, and whether the grant behind it has
    lapsed all decide what is CONSTRUCTED (admission mode, terminal-envelope
    scope, toolset resolution), so each must still rebuild."""

    base = {"mode": "unbounded", "source": "operator", "expired": False}
    before = _digests(
        resolvers=_resolvers(permission_state=lambda _p, **_kw: dict(base))
    )
    for name, value in (
        ("mode", "read_only"),
        ("source", "runtime_default"),
        ("expired", True),
    ):
        edited = {**base, name: value}
        after = _digests(
            resolvers=_resolvers(permission_state=lambda _p, **_kw: dict(edited))
        )
        assert _moved(before, after) == {"permissions"}, (
            f"a permission {name} change no longer rotates the reuse key"
        )


def test_the_tool_contract_is_named_and_still_rotates_the_key():
    """``tool_contract`` may NOT be dropped, however volatile it is.

    ``_construct_agent`` builds the actor from these two lists and
    ``_prepare_resident_persona_chat_agent`` does not re-apply them on reuse --
    it refreshes callbacks, the cache scope and the iteration cap and nothing
    else. An actor whose tool surface moved is stale, so this rebuild is correct
    behaviour; the receipt's job is to say so by NAME.
    """

    before = _digests()
    after = _digests(
        resolvers=_resolvers(
            tool_contract=lambda _p, **_kw: {
                "enabled_toolsets": ["search", "mcp-launcher_qa"]
            }
        )
    )
    assert _moved(before, after) == {"tool_contract"}


def test_each_signature_input_is_named_by_exactly_one_component():
    """A diff is only useful if the name points at ONE input. Every suspect the
    19:03 diagnosis had to consider gets its own component."""

    baseline = _digests()
    cases = {
        "surface_prompt_sha256": dict(surface_prompt="operator surface"),
        "root": dict(session_id="chat-root-2"),
        "model": dict(
            model_selection={
                "effective_provider": "anthropic",
                "effective_model": "sonnet",
            }
        ),
        "provider": dict(
            model_selection={
                "effective_provider": "openai-codex",
                "effective_model": "opus",
            }
        ),
        # NOT ``relevant_config_revision``: a ``default_model`` edit is named by
        # ``model`` (the cascade resolves it before anything is built), and the
        # config component now hashes an ALLOWLIST projection rather than the
        # loaded document — see ``ACTOR_CONFIG_IDENTITY_FIELDS`` and the
        # 2026-08-23T21:38:29Z receipt. Its nameability is witnessed instead by
        # ``test_a_NAMED_actor_config_field_still_rotates_the_key``, which is the
        # only shape that can witness it: with the allowlist empty there is no
        # config edit left that SHOULD move this component.
        "runtime_root": dict(resolvers=_resolvers(store_root=lambda: "X:/other/root")),
        "instance_revision": dict(instance=_instance(display_name="Renamed")),
        # NOT ``hermes_profile``: that one input is deliberately named twice —
        # by ``persona_revision`` and by the standalone ``profile`` — because
        # the profile binding is read directly as well as through the record.
        # Two names for one input is fine for a receipt; two inputs sharing one
        # name is not, which is what this table actually guards.
        "persona_revision": dict(persona=_persona(skills=("harness-qa-verdict",))),
    }
    for component, override in cases.items():
        assert _moved(baseline, _digests(**override)) == {component}, (
            f"{component} is no longer the one component that names this input"
        )


def test_a_steered_chat_goal_is_hud_content_not_actor_identity():
    """``current_chat_goal`` left ``INSTANCE_IDENTITY_FIELDS`` for the reason
    ``goal_id`` was never in it: its readers are the chat-list title and the
    situational HUD, and the HUD reaches the model as per-turn ENVELOPE content
    a resident actor is handed fresh every turn. A steer changes what the next
    turn SAYS, not what its actor IS."""

    from agent_runtime.chats import INSTANCE_IDENTITY_FIELDS

    assert "current_chat_goal" not in INSTANCE_IDENTITY_FIELDS
    persona, instance = _live_records()
    before = _digests(persona=persona, instance=instance)
    instance.current_chat_goal = "Ship the chat-turn prep cost stage"
    assert _moved(before, _digests(persona=persona, instance=instance)) == set()


# ── (7) the config component: an AMBIENT document is not an actor fact ──────
#
# Live receipt (2026-08-23T21:38:29Z, root
# ``persona_chat_personainst_neko_supervisor_agent_f6f7a51b_66a438245225``):
# ``resident_signature_diff … components=relevant_config_revision`` — and then
# again at 21:39:07, 21:39:19, 21:40:36 and 21:40:40. EVERY turn of that chat
# rebuilt its actor, always on that ONE component, while no config file was
# written in the window and the loader hashes a static file identically twice in
# one process and across two processes.
#
# What moved was not the file: it was WHICH file. ``load_agent_runtime_config()``
# resolves ``get_hermes_home()/config.yaml``, and with no context-local override
# on the turn's thread that is the process-global ``HERMES_HOME`` — which the
# snapshot builder's readiness walk rewrites every few seconds, once per persona,
# via ``persona_profile_context``. The two tests below are that hazard and the
# rule that answers it.


def test_the_config_document_a_turn_resolves_is_AMBIENT(tmp_path, monkeypatch):
    """The hazard, reproduced: another thread's ambient ``HERMES_HOME`` write
    decides which ``config.yaml`` THIS thread loads — and a profile binding no
    longer is such a write.

    ``persona_profile_context`` used to mirror ``os.environ["HERMES_HOME"]``
    process-globally, and the readiness walk entered it per persona on another
    thread every few seconds. The mirror retired after run-serialization S5, so
    the binding half below must NOT move this thread's document. The raw-write
    half stays: any ambient write still would, which is why the reuse key must
    not depend on the ambient document.
    """

    import os
    import threading

    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.agents import persona_profile_context
    from agent_runtime.install_roots import PersonaProfileBinding

    turn_home = tmp_path / "profiles" / "base"
    walked_home = tmp_path / "profiles" / "qa"
    for home, model in ((turn_home, "opus"), (walked_home, "sonnet")):
        home.mkdir(parents=True)
        (home / "config.yaml").write_text(
            f"agent_runtime:\n  default_model: {model}\n", encoding="utf-8"
        )

    monkeypatch.setenv("HERMES_HOME", str(turn_home))
    assert load_agent_runtime_config().default_model == "opus"

    def _during(hold) -> str:
        entered, release = threading.Event(), threading.Event()

        def _walk():
            with hold():
                entered.set()
                release.wait(10)

        walker = threading.Thread(target=_walk, daemon=True)
        walker.start()
        try:
            assert entered.wait(10), "the walker never entered its scope"
            return load_agent_runtime_config().default_model
        finally:
            release.set()
            walker.join(10)

    binding = PersonaProfileBinding(persona_id="qa", hermes_profile="qa", profile_home=walked_home)
    assert _during(lambda: persona_profile_context(binding)) == "opus"

    from contextlib import contextmanager

    @contextmanager
    def _raw_env_write():
        os.environ["HERMES_HOME"] = str(walked_home)
        try:
            yield
        finally:
            os.environ["HERMES_HOME"] = str(turn_home)

    # This thread asked for nothing. An ambient write hands it the walker's profile.
    assert _during(_raw_env_write) == "sonnet"
    assert load_agent_runtime_config().default_model == "opus"


def _two_config_homes(tmp_path):
    """A ``base`` and a ``qa`` profile home whose ``config.yaml`` files differ.

    Different MODEL so ``load_agent_runtime_config()`` can tell them apart, and
    different SIZE so ``chat_lane_bundle``'s ``(mtime_ns, size)`` revision can
    too — a same-size pair would let the revision test pass by coincidence on a
    filesystem whose mtime granularity happened to collapse the two writes.
    """

    turn_home = tmp_path / "profiles" / "base"
    walked_home = tmp_path / "profiles" / "qa"
    for home, body in (
        (turn_home, "agent_runtime:\n  default_model: opus\n"),
        (
            walked_home,
            "agent_runtime:\n  default_model: sonnet\n"
            "  mission_chat:\n    default_max_seconds: 900\n",
        ),
    ):
        home.mkdir(parents=True)
        (home / "config.yaml").write_text(body, encoding="utf-8")
    return turn_home, walked_home


def _readiness_walk_gate(monkeypatch, walked_home):
    """Park a REAL ``profile_readiness_for_persona`` walk inside its binding.

    The gate is ``profile_readiness.cached_yaml_file``, which the walk calls
    from INSIDE the profile binding (``profile_readiness.py`` — the
    ``config.yaml`` read). Wrapping it holds the walk open at exactly the point
    the hazard is about, through the readiness ENTRY POINT rather than by
    entering the context manager by hand: what is under test is what the
    snapshot builder does, not what ``persona_profile_context`` does.

    Returns ``(entered, release, run, observed)`` where ``observed`` collects the
    home the walk itself resolves, so a green run cannot be one where the walk
    silently bound nothing.
    """

    import threading

    from agent_runtime.agents import profile_context
    from agent_runtime.agents import profile_readiness
    from agent_runtime.vocabulary import AgentPersona
    from hermes_constants import get_hermes_home

    entered = threading.Event()
    release = threading.Event()
    observed: list[str] = []
    real = profile_readiness.cached_yaml_file

    def _gated(path, default=None):
        observed.append(str(get_hermes_home()))
        entered.set()
        release.wait(10)
        return real(path, default=default)

    monkeypatch.setattr(profile_readiness, "cached_yaml_file", _gated)
    monkeypatch.setattr(profile_context, "profile_exists", lambda name: name == "qa")
    monkeypatch.setattr(profile_context, "get_profile_dir", lambda name: walked_home)

    persona = AgentPersona(
        id="qa",
        display_name="QA",
        role="qa",
        model=None,
        provider=None,
        api_mode=None,
        system_prompt_path="personas/qa/system.md",
        hermes_profile="qa",
        skills=[],
    )
    answer: list[dict] = []

    def _run():
        answer.append(profile_readiness.profile_readiness_for_persona(persona))

    return entered, release, _run, observed, answer


def test_a_READINESS_walk_does_not_change_what_a_concurrent_turn_RESOLVES(
    tmp_path, monkeypatch
):
    """THE fix at the source, driven through the readiness entry point.

    The sibling above witnesses that ``persona_profile_context`` — the
    env-EXPORTING mode, which keeps its ``WORKDIR_LOCK`` invariant — really
    does rebind the process. This asserts that the SNAPSHOT lane no longer uses
    it: ``profile_readiness_for_persona`` binds context-locally
    (``persona_profile_context``), so a walk standing in ``qa`` is invisible to
    every other thread.

    *Killing mutation:* point ``profile_readiness`` back at
    ``persona_profile_context``. *Probed field:* what the OTHER thread's
    ``load_agent_runtime_config()`` returns while the walk is parked.
    """

    import threading

    from agent_runtime.store import load_agent_runtime_config

    turn_home, walked_home = _two_config_homes(tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(turn_home))
    assert load_agent_runtime_config().default_model == "opus"

    entered, release, run, observed, answer = _readiness_walk_gate(
        monkeypatch, walked_home
    )
    walker = threading.Thread(target=run, daemon=True)
    walker.start()
    try:
        assert entered.wait(10), "the readiness walk never reached its config read"
        during_walk = load_agent_runtime_config()
        env_during_walk = os.environ.get("HERMES_HOME")
    finally:
        release.set()
        walker.join(10)

    # The walk really did bind qa — for ITSELF.
    assert observed and observed[0] == str(walked_home)
    assert answer and answer[0]["hermes_profile"] == "qa"
    # ...and this thread, which asked for nothing, kept its own profile.
    assert during_walk.default_model == "opus"
    assert env_during_walk == str(turn_home)
    assert load_agent_runtime_config().default_model == "opus"


def test_a_READINESS_walk_does_not_move_the_chat_lane_BUNDLE_config_revisions(
    tmp_path, monkeypatch
):
    """The ~1.3-1.9 s receipt's mechanism, pinned at the component that owns it.

    ``chat_lane_bundle``'s key carries ``(mtime_ns, size)`` of the ROOT and the
    ACTIVE ``config.yaml``, and the active one is ``get_hermes_home()/config.yaml``.
    Under the hazard a concurrent readiness walk moved that identity to another
    profile's file, so the memo could not hold and the whole visibility
    composition — the ``check_fn`` probe sweep included — was re-resolved
    mid-turn (2026-08-23 live turns: ``visibility_bundle_builds=3/6`` and 11
    probe rounds on turns overlapping a walk, against a 453 ms bundle-free turn).

    Asserting on ``_config_revisions()`` rather than on a built bundle is
    deliberate: it is the one component the race could touch, and it can be
    read without a store, a registry or a probe sweep — so a red here names the
    hazard rather than some other input having moved.
    """

    import threading

    from agent_runtime.chat_tools.chat_lane_bundle import _config_revisions

    turn_home, walked_home = _two_config_homes(tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(turn_home))
    before = _config_revisions()

    entered, release, run, observed, _answer = _readiness_walk_gate(
        monkeypatch, walked_home
    )
    walker = threading.Thread(target=run, daemon=True)
    walker.start()
    try:
        assert entered.wait(10), "the readiness walk never reached its config read"
        during_walk = _config_revisions()
    finally:
        release.set()
        walker.join(10)

    assert observed and observed[0] == str(walked_home)
    assert during_walk == before, (
        "a background readiness walk moved this turn's chat-lane bundle key; "
        "every overlapping turn re-resolves the whole visibility composition"
    )
    assert _config_revisions() == before


def _prompt_observability_walk_gate(monkeypatch, walked_home):
    """Park a REAL ``prompt_observability_section`` build inside its binding.

    The sibling of ``_readiness_walk_gate``, one snapshot section over. The gate
    is ``prompt_observability.skills_resolver._installed_skill_catalog``, the first call the
    per-persona body makes INSIDE ``skill_profile_context`` on a cache miss (a
    fresh ``_SkillObservabilityResolver`` guarantees the miss).

    Driven through ``prompt_observability_section`` rather than through
    ``mission_chat_prompt_observability`` directly: the loop over the roster IS
    the lane that bills ``prompt_observability:4520`` on a cold build, and it is
    what puts this binding on the builder thread once per persona instance.
    """

    import threading

    from agent_runtime import prompt_observability
    from agent_runtime.agents import profile_context
    from hermes_constants import get_hermes_home

    entered = threading.Event()
    release = threading.Event()
    observed: list[str] = []
    real = prompt_observability.skills_resolver._installed_skill_catalog

    def _gated():
        observed.append(str(get_hermes_home()))
        entered.set()
        release.wait(10)
        return real()

    monkeypatch.setattr(prompt_observability.mission_chat, "_installed_skill_catalog", _gated)
    monkeypatch.setattr(prompt_observability.skills_context, "_installed_skill_catalog", _gated)
    monkeypatch.setattr(prompt_observability.skills_resolver, "_installed_skill_catalog", _gated)
    monkeypatch.setattr(
        prompt_observability.catalog_store, "load_latest_prompt_observability_contexts", list
    )
    monkeypatch.setattr(
        prompt_observability.context_store, "load_latest_prompt_observability_contexts", list
    )
    monkeypatch.setattr(profile_context, "profile_exists", lambda name: name == "qa")
    monkeypatch.setattr(profile_context, "get_profile_dir", lambda name: walked_home)

    persona = types.SimpleNamespace(
        id="qa", hermes_profile="qa", display_name="QA", role="qa", skills=[]
    )
    instance = types.SimpleNamespace(
        id="personainst_qa", persona_id="qa", session_id="persona_chat_qa"
    )
    section: list[dict] = []

    def _run():
        section.append(
            prompt_observability_section(
                personas=[persona], persona_instances=[instance]
            )
        )

    return entered, release, _run, observed, section


def test_a_PROMPT_OBSERVABILITY_build_does_not_change_what_a_turn_RESOLVES(
    tmp_path, monkeypatch
):
    """The readiness walk's sibling, on the section that costs four times as much.

    ``prompt_observability_section`` enters a persona profile binding once per
    roster instance on the snapshot builder thread, holding no
    ``WORKDIR_LOCK`` — the identical hazard, and a wider window
    (``sections_top=prompt_observability:4520`` against ``agents_readiness:4366``
    on the 2026-08-22 cold boot).

    *Killing mutation:* point ``prompt_observability`` back at
    ``persona_profile_context``. *Probed field:* what the OTHER thread's
    ``load_agent_runtime_config()`` returns while the build is parked.
    """

    import threading

    from agent_runtime.store import load_agent_runtime_config

    turn_home, walked_home = _two_config_homes(tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(turn_home))
    assert load_agent_runtime_config().default_model == "opus"

    entered, release, run, observed, section = _prompt_observability_walk_gate(
        monkeypatch, walked_home
    )
    builder = threading.Thread(target=run, daemon=True)
    builder.start()
    try:
        assert entered.wait(10), "the observability build never reached its skill walk"
        during_build = load_agent_runtime_config()
        env_during_build = os.environ.get("HERMES_HOME")
    finally:
        release.set()
        builder.join(10)

    # The build really did bind qa — for ITSELF.
    assert observed and observed[0] == str(walked_home)
    assert section and section[0]["chat_contexts"]
    # ...and this thread, which asked for nothing, kept its own profile.
    assert during_build.default_model == "opus"
    assert env_during_build == str(turn_home)
    assert load_agent_runtime_config().default_model == "opus"


def test_a_PROMPT_OBSERVABILITY_build_does_not_move_the_BUNDLE_config_revisions(
    tmp_path, monkeypatch
):
    """Same receipt mechanism as the readiness sibling, same component.

    Whichever snapshot section holds the binding, the cost lands in the same
    place: ``chat_lane_bundle``'s key carries the ACTIVE ``config.yaml``'s
    ``(mtime_ns, size)``, so a turn overlapping the build re-resolves the whole
    visibility composition.
    """

    import threading

    from agent_runtime.chat_tools.chat_lane_bundle import _config_revisions

    turn_home, walked_home = _two_config_homes(tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(turn_home))
    before = _config_revisions()

    entered, release, run, observed, _section = _prompt_observability_walk_gate(
        monkeypatch, walked_home
    )
    builder = threading.Thread(target=run, daemon=True)
    builder.start()
    try:
        assert entered.wait(10), "the observability build never reached its skill walk"
        during_build = _config_revisions()
    finally:
        release.set()
        builder.join(10)

    assert observed and observed[0] == str(walked_home)
    assert during_build == before, (
        "a background prompt-observability build moved this turn's chat-lane "
        "bundle key; every overlapping turn re-resolves its visibility"
    )
    assert _config_revisions() == before


def test_an_AMBIENT_config_document_cannot_rotate_the_reuse_key(tmp_path, monkeypatch):
    """THE fix, stated as a rule: two different config DOCUMENTS, one actor.

    Both objects here are real :func:`load_agent_runtime_config` results — the
    same call the turn makes, on two different ambient homes. Nothing about the
    chat, the persona, the instance, the model selection, the tool contract or
    the permission answer differs between the two builds, so no component may
    move: what the actor IS did not change when the process was briefly pointed
    somewhere else.

    *Killing mutation:* fold the whole config object back into the key
    (``_revision_hash(_as_plain(config))``). *Probed field:* the moved-component
    set of the two real builds.
    """

    from agent_runtime.store import load_agent_runtime_config

    homes = {}
    for name, body in (
        ("base", "agent_runtime:\n  default_model: opus\n"),
        (
            "qa",
            "agent_runtime:\n"
            "  default_model: sonnet\n"
            "  mission_chat:\n    default_max_seconds: 900\n"
            "  personas:\n    qa:\n      display_name: QA\n",
        ),
    ):
        home = tmp_path / "profiles" / name
        home.mkdir(parents=True)
        (home / "config.yaml").write_text(body, encoding="utf-8")
        monkeypatch.setenv("HERMES_HOME", str(home))
        homes[name] = load_agent_runtime_config()

    assert homes["base"] != homes["qa"], "the two documents must really differ"

    persona, instance = _live_records()
    before = _digests(persona=persona, instance=instance, config=homes["base"])
    after = _digests(persona=persona, instance=instance, config=homes["qa"])
    assert _moved(before, after) == set(), (
        "the ambient config document rotated the resident-actor reuse key; every "
        "turn taken while a background readiness walk holds another profile "
        "rebuilds its actor"
    )


def test_a_NAMED_actor_config_field_still_rotates_the_key(monkeypatch):
    """The allowlist is a live mechanism, not a decorative empty tuple.

    ``ACTOR_CONFIG_IDENTITY_FIELDS`` is empty today because the audit above it
    found no config field an actor's construction consumes that some other
    component does not already state in RESOLVED form. The day one appears, it is
    named there — and naming it must be all it takes.
    """

    from agent_runtime.chats import persona_chat_identity as module

    monkeypatch.setattr(module, "ACTOR_CONFIG_IDENTITY_FIELDS", ("default_model",))
    before = _digests(config=_Config())
    after = _digests(config=_Config(default_model="sonnet"))
    assert _moved(before, after) == {"relevant_config_revision"}


def test_the_digests_carry_no_component_VALUES():
    """The map is one-way by construction. The components include
    prompt-adjacent material (the surface-prompt hash, the resolved tool
    contract); the diagnostic is which one moved, never what it moved to."""

    context = _build(surface_prompt="a secret operator surface prompt")
    digests = context.runtime_signature_digests
    blob = "".join(digests.values())
    assert "secret" not in blob and "search" not in blob
    assert all(
        len(value) == 64 and set(value) <= set("0123456789abcdef")
        for value in digests.values()
    )


# ── (H5b) repo slots: the assigned slots' CLAUDE.md + AGENTS.md, one section each ──
#
# Plan ``build-running-work-2026-10-04.md`` §3.3 (OWNER 2026-10-04 correction, example and
# full-stack rulings). These arms run the REAL slot loader over a real workspace document
# and real machine roots: the default ``load_slot_context`` resolver is not faked.


#: An explicit both-files declaration — the override of the one-file default (RT-SLOT-ONE-CONTEXT-FILE-DEFAULT).
BOTH = ["CLAUDE.md", "AGENTS.md"]


def _slot_workspace(tmp_path, files_by_slot, *, context_files=None):
    from agent_runtime.install_roots import machine_roots_cache_clear, write_machine_roots
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.workspaces import declare

    machine_roots_cache_clear()
    workspace = WorkspaceStore().create(name="Full stack").id
    roots = {}
    for slot, files in files_by_slot.items():
        checkout = tmp_path / "checkouts" / slot
        checkout.mkdir(parents=True)
        for name, body in files.items():
            (checkout / name).write_text(body, encoding="utf-8")
        roots[slot] = str(checkout)
    write_machine_roots({}, workspace_roots={workspace: roots}, dry_run=False)
    context = {"context": {"files": context_files}} if context_files is not None else {}
    declare(workspace, [{"name": slot, "repo": {"clone_url": f"https://x/{slot}.git"}, **context} for slot in files_by_slot],
            issued_at="2026-10-04T12:00:00+00:00", machine="mach_test")
    return workspace, roots


def _slot_instance(workspace, slots, primary=None):
    return types.SimpleNamespace(**vars(_instance()), workspace_id=workspace, assigned_slots=slots, primary_slot=primary)


def _slot_build(instance, **overrides):
    from agent_runtime.prompt_observability import load_workspace_agents_context

    resolvers = _resolvers(load_workspace_agents=load_workspace_agents_context)
    assert resolvers.load_slot_context is None  # unset = the REAL loader through workspaces, never a fake
    return _build(instance=instance, resolvers=resolvers, **overrides)


def test_one_slot_declaring_both_files_is_two_sections_headed_by_the_slot(tmp_path):
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": {"CLAUDE.md": "claude rules", "AGENTS.md": "agent rules"}},
                                        context_files=BOTH)
    context = _slot_build(_slot_instance(workspace, ["launcher"]))
    content = context.workspace_agents_content
    assert content.index("## launcher — CLAUDE.md\n\nclaude rules") < content.index("## launcher — AGENTS.md\n\nagent rules")
    labels = [item["label"] for item in context.workspace_agents_receipt["slots"]]
    assert labels == ["launcher/CLAUDE.md", "launcher/AGENTS.md"]


POINTER_AGENTS = "# Canonical Context\n\n[`CLAUDE.md`](CLAUDE.md) is the single canonical agent-context file."


def test_an_undeclared_slot_over_a_pointer_agents_md_loads_only_claude_md(tmp_path):
    """RT-SLOT-ONE-CONTEXT-FILE-DEFAULT: Eternia's shape — a big CLAUDE.md, an AGENTS.md that only points at it.

    Mutation: make ``default_context_choice`` return ``AGENTS.md`` whenever it has content -> red.
    """
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": {"CLAUDE.md": "claude rules", "AGENTS.md": POINTER_AGENTS}})
    context = _slot_build(_slot_instance(workspace, ["launcher"]))
    assert context.workspace_agents_content == "## launcher — CLAUDE.md\n\nclaude rules"
    by_label = {item["label"]: item for item in context.workspace_agents_receipt["slots"]}
    assert by_label["launcher/CLAUDE.md"]["default_choice"] == "agents_md_points_at_claude_md"
    assert (by_label["launcher/AGENTS.md"]["status"], by_label["launcher/AGENTS.md"]["evidence"]) == (
        "not_default", "agents_md_points_at_claude_md")


def test_an_undeclared_slot_over_a_substantive_agents_md_loads_only_agents_md(tmp_path):
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": {"CLAUDE.md": "claude rules", "AGENTS.md": "agent rules"}})
    context = _slot_build(_slot_instance(workspace, ["launcher"]))
    assert context.workspace_agents_content == "## launcher — AGENTS.md\n\nagent rules"
    by_label = {item["label"]: item for item in context.workspace_agents_receipt["slots"]}
    assert by_label["launcher/AGENTS.md"]["default_choice"] == "agents_md_has_own_content"
    assert by_label["launcher/CLAUDE.md"]["status"] == "not_default"


def test_an_explicit_both_declaration_still_loads_both_over_a_pointer(tmp_path):
    """Positive control for the default: the declaration's list is the override, whatever the files say."""
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": {"CLAUDE.md": "claude rules", "AGENTS.md": POINTER_AGENTS}},
                                        context_files=BOTH)
    context = _slot_build(_slot_instance(workspace, ["launcher"]))
    assert context.workspace_agents_content.count("## launcher — ") == 2
    assert all("default_choice" not in item for item in context.workspace_agents_receipt["slots"])


@pytest.mark.parametrize(("agents", "claude", "expected"), [
    ("agent rules", "claude rules", ("AGENTS.md", "agents_md_has_own_content")),
    (POINTER_AGENTS, "claude rules", ("CLAUDE.md", "agents_md_points_at_claude_md")),
    (None, "claude rules", ("CLAUDE.md", "agents_md_missing_or_empty")),
    ("  \n", "claude rules", ("CLAUDE.md", "agents_md_missing_or_empty")),
    (POINTER_AGENTS, None, ("AGENTS.md", "claude_md_missing_or_empty")),
    ("see CLAUDE.md\n" + "x" * 5000, "claude rules", ("AGENTS.md", "agents_md_has_own_content")),
    (None, None, (None, "agents_md_missing_or_empty")),
], ids=["own", "pointer", "no-agents", "blank-agents", "pointer-no-claude", "big-names-claude", "neither"])
def test_default_context_choice_table(agents, claude, expected):
    from agent_runtime.workspaces import default_context_choice

    assert default_context_choice(agents, claude) == expected


def test_two_slots_load_four_sections_and_only_the_primary_grounds_the_workdir(tmp_path):
    workspace, roots = _slot_workspace(tmp_path, {
        "backend": {"CLAUDE.md": "be claude", "AGENTS.md": "be agents"},
        "launcher": {"CLAUDE.md": "fe claude", "AGENTS.md": "fe agents"},
    }, context_files=BOTH)
    context = _slot_build(_slot_instance(workspace, ["backend", "launcher"], primary="launcher"))
    assert context.workspace_agents_content.count("## ") == 4
    assert context.primary_slot_path == roots["launcher"]
    assert context.workspace_agents_receipt["primary_source"] == "explicit"
    from agent_runtime.chat_turn import WORKDIR_SOURCE_PRIMARY_SLOT, resolve_mission_chat_workdir

    workdir = resolve_mission_chat_workdir(primary_slot_path=context.primary_slot_path, repo_scope=roots["backend"])
    assert workdir.source == WORKDIR_SOURCE_PRIMARY_SLOT and os.path.samefile(workdir.path, roots["launcher"])


def test_an_unset_primary_is_the_first_assigned_and_says_so(tmp_path):
    workspace, roots = _slot_workspace(tmp_path, {"backend": {"AGENTS.md": "b"}, "launcher": {"AGENTS.md": "l"}})
    context = _slot_build(_slot_instance(workspace, ["backend", "launcher"]))
    assert context.primary_slot_path == roots["backend"]
    assert context.workspace_agents_receipt["primary_source"] == "first_assigned"


def test_a_missing_claude_md_is_a_receipt_and_the_agents_md_still_loads(tmp_path):
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": {"AGENTS.md": "agent rules"}})
    context = _slot_build(_slot_instance(workspace, ["launcher"]))
    by_label = {item["label"]: item for item in context.workspace_agents_receipt["slots"]}
    assert by_label["launcher/CLAUDE.md"]["status"] == "missing"
    assert by_label["launcher/AGENTS.md"]["status"] == "loaded"
    assert context.workspace_agents_content == "## launcher — AGENTS.md\n\nagent rules"


def test_the_agents_file_alias_is_ignored_under_an_assignment(tmp_path):
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": {"AGENTS.md": "slot rules"}})
    alias = tmp_path / "elsewhere" / "AGENTS.md"
    alias.parent.mkdir()
    alias.write_text("alias rules", encoding="utf-8")
    context = _slot_build(_slot_instance(workspace, ["launcher"]), agents_file=str(alias))
    assert "alias rules" not in context.workspace_agents_content
    assert context.workspace_agents_receipt["agents_file"]["status"] == "superseded_by_assignment"
    assert context.workspace_agents_path is None


def test_an_empty_assignment_loads_nothing_never_all(tmp_path):
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": {"AGENTS.md": "slot rules"}})
    context = _slot_build(_slot_instance(workspace, []))
    assert context.slot_context is None
    assert context.workspace_agents_content is None
    assert context.primary_slot_path is None
