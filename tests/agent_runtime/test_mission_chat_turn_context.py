"""What one chat turn's agent is told, read on the finished text.

The builder (``build_mission_chat_turn_context``) is what the session owner's turn asks for; its impure seams are
faked here so it runs with no runtime root. The slot tests run the REAL slot loader over a real workspace document.
"""

from __future__ import annotations

import os
import threading
import types
from dataclasses import dataclass

import pytest

from agent_runtime.chat_turn import MissionChatTurnResolvers, build_mission_chat_turn_context
from agent_runtime.console import CAPABILITY_HUD_KEY
from agent_runtime.prompt_observability.agent_section import prompt_observability_section
from agent_runtime.vocabulary import extract_runtime_context_envelope


@dataclass
class _Persona:
    id: str = "dev"
    display_name: str = "Launcher Dev"
    role: str = "dev"
    skills: tuple[str, ...] = ("harness-dev-delivery",)
    hermes_profile: str = "dev"


def _instance():
    return types.SimpleNamespace(id="personainst_dev", persona_id="dev", role="dev", display_name="Launcher Dev")


_CAPABILITY = {
    "toolsets_dropped": ["file", "terminal"],
    "restorable_via": ["agent_runtime.chat_lane.restore_toolsets.dev"],
}
_MCP_LINE = "- MCP: launcher_qa (not admitted)."


def _resolvers(**overrides) -> MissionChatTurnResolvers:
    """Every impure seam faked, so the builder runs with no runtime root."""

    base = dict(
        required_preload_skills=lambda skills, root_registries=None: ["harness-dev-delivery"],
        build_preloaded_skills_prompt=lambda names, **_kw: ("SKILL BODY for " + ",".join(names), list(names), []),
        load_workspace_agents=lambda _agents_file: None,
        capability_block=lambda _persona, **_kw: dict(_CAPABILITY),
        situational_hud=lambda _instance, **kw: {
            "scope": {"workspace": "alpha"}, "turn_budget": kw["turn_budget"], CAPABILITY_HUD_KEY: kw["capability"]},
        admission_line=lambda _persona, **_kw: _MCP_LINE,
        settled_tool_surface=lambda: None,
    )
    return MissionChatTurnResolvers(**{**base, **overrides})


def _build(**overrides):
    kwargs = dict(persona=_Persona(), instance=_instance(), session_id="chat-root-1", native_history=[],
                  max_seconds=240.0, resolvers=_resolvers())
    return build_mission_chat_turn_context(**{**kwargs, **overrides})


@pytest.mark.parametrize("delivery", ["snapshot", "unchanged", "unavailable"])
def test_every_delivery_tells_the_agent_its_clock_and_what_it_lost_and_strips_off_the_message(delivery):
    """The account rides the tail, never the hashed body: a stub delivery would leave it stale or drop it whole."""

    context = _build()
    assert "Dropped on this lane" not in context.situational_hud_body()
    object.__setattr__(context, "situational_hud_delivery", delivery)
    if delivery == "unavailable":
        object.__setattr__(context, "situational_hud_revision", "hud_unavailable")
    envelope = context.runtime_context_envelope(context_id="ctx_abc123")
    for line in ("Wall budget", "Dropped on this lane", _MCP_LINE):
        assert line in envelope
    remainder, metadata = extract_runtime_context_envelope(f"hello\n\n{envelope}")
    assert remainder == "hello" and metadata["delivery"] == delivery


def _boom(*_args, **_kw):
    raise RuntimeError("exploded")


@pytest.mark.parametrize(("broken", "lost"), [
    ("admission_line", _MCP_LINE), ("build_preloaded_skills_prompt", "SKILL BODY"), ("settled_tool_surface", None)])
def test_a_part_that_fails_costs_its_own_line_never_the_turn(broken, lost):
    context = _build(resolvers=_resolvers(**{broken: _boom}))
    told = context.skill_preload_prompt + context.volatile_tail
    assert "Dropped on this lane" in told
    if lost is not None:
        assert lost not in told and lost in _build().skill_preload_prompt + _build().volatile_tail


def test_a_turn_with_no_stated_budget_has_no_wall_clock():
    """RT-CHAT-TURN-FOUR-MINUTE-CLOCK: no budget, so the agent is told of no clock."""

    context = _build(max_seconds=None)
    assert "Wall budget" not in context.volatile_tail
    assert not context.situational_hud.get("turn_budget")


# ── a roster walk standing in another profile is invisible to a turn on another thread ──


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
    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.profile_exists", lambda name: name == "qa")
    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.get_profile_dir", lambda name: walked_home)

    persona = AgentPersona(
        id="qa",
        display_name="QA",
        role="qa",
        hermes_profile="qa",
        skills=[],
    )
    answer: list[dict] = []

    def _run():
        answer.append(profile_readiness.profile_readiness_for_persona(persona))

    return entered, release, _run, observed, answer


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

    from agent_runtime import prompt_observability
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
    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.profile_exists", lambda name: name == "qa")
    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.get_profile_dir", lambda name: walked_home)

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


@pytest.mark.parametrize("walk_gate", [_readiness_walk_gate, _prompt_observability_walk_gate])
def test_a_roster_walk_in_another_profile_never_changes_what_a_turn_resolves(tmp_path, monkeypatch, walk_gate):
    """*Killing mutation:* the walk's profile binding writes ``os.environ["HERMES_HOME"]``.

    The chat-lane bundle's key carries the active ``config.yaml``'s revision, so a leak would also rebuild every
    overlapping turn's tool surface.
    """

    from agent_runtime.chat_tools.chat_lane_bundle import _config_revisions
    from agent_runtime.runtime_config import load_agent_runtime_config

    def _seen():
        return load_agent_runtime_config().default_model, os.environ.get("HERMES_HOME"), _config_revisions()

    turn_home, walked_home = _two_config_homes(tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(turn_home))
    before = _seen()
    assert before[:2] == ("opus", str(turn_home))
    entered, release, run, observed, answer = walk_gate(monkeypatch, walked_home)
    walker = threading.Thread(target=run, daemon=True)
    walker.start()
    try:
        assert entered.wait(10), "the walk never reached its profile read"
        during = _seen()
    finally:
        release.set()
        walker.join(10)
    assert observed[0] == str(walked_home) and answer, "the walk really bound its own profile"
    assert during == before and _seen() == before


# ── the assigned repo slots' CLAUDE.md + AGENTS.md, one section each ──


#: An explicit both-files declaration: the override of the one-file default (RT-SLOT-ONE-CONTEXT-FILE-DEFAULT).
BOTH = ["CLAUDE.md", "AGENTS.md"]
POINTER_AGENTS = "# Canonical Context\n\n[`CLAUDE.md`](CLAUDE.md) is the single canonical agent-context file."


def _slot_workspace(tmp_path, files_by_slot, *, context_files=None):
    from agent_runtime.install_roots import write_machine_roots
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.workspace_admin.workspace_slot_declare import declare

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


@pytest.mark.parametrize(("files", "declared", "expected"), [
    ({"CLAUDE.md": "claude rules", "AGENTS.md": "agent rules"}, BOTH,
     "## launcher — CLAUDE.md\n\nclaude rules\n\n## launcher — AGENTS.md\n\nagent rules"),
    ({"CLAUDE.md": "claude rules", "AGENTS.md": POINTER_AGENTS}, None, "## launcher — CLAUDE.md\n\nclaude rules"),
    ({"CLAUDE.md": "claude rules", "AGENTS.md": "agent rules"}, None, "## launcher — AGENTS.md\n\nagent rules"),
    ({"AGENTS.md": "agent rules"}, BOTH, "## launcher — AGENTS.md\n\nagent rules"),
], ids=["both", "pointer", "own", "one-missing"])
def test_the_agent_is_told_the_files_its_slot_declares(tmp_path, files, declared, expected):
    workspace, _roots = _slot_workspace(tmp_path, {"launcher": files}, context_files=declared)
    assert _slot_build(_slot_instance(workspace, ["launcher"])).workspace_agents_content == expected
    assert _slot_build(_slot_instance(workspace, [])).workspace_agents_content is None, "nothing assigned: never all"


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


@pytest.mark.parametrize(("primary", "grounded"), [("launcher", "launcher"), (None, "backend")])
def test_only_the_primary_slot_grounds_the_turn_and_the_first_is_primary_when_unset(tmp_path, primary, grounded):
    workspace, roots = _slot_workspace(tmp_path, {"backend": {"AGENTS.md": "b"}, "launcher": {"AGENTS.md": "l"}})
    context = _slot_build(_slot_instance(workspace, ["backend", "launcher"], primary=primary))
    assert context.workspace_agents_content.count("## ") == 2
    assert os.path.samefile(context.workdir.path, roots[grounded])
