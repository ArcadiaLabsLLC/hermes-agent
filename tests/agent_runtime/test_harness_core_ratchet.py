"""The S0a ratchet: 34 tools (44 before v0.23.1), 0 withheld, 0 requirement failures, per persona.

Plan: ``docs/agent-runtime-harness/archive/s0a-atlas-cleanup.md`` §2 A3.

Baseline this replaces, measured 2026-09-03 on the live box with
``HERMES_HOME=X:\\Eternia\\.hermes``: every one of the four mission personas
resolved 32 registered toolsets, **79** callable tools, **17** withheld (12
``kanban_*`` + 5 ``feishu_*``, hygiene-blocked on every turn because "everything"
included them) and 1-3 ``requirement_failures`` — every one of those for a server
``--explain-mcp`` reported as ADMITTED. After A1-A3: **43 / 0 / 0**, with
``model_tool_tokens`` 2142 -> 1149 (1177 after S2b's ``agent_chat_installs``).

Three things are pinned here, and none of them is a style preference:

1. The COUNT, so a toolset silently joining or leaving ``harness_core`` shows up
   as a diff instead of as prompt weight nobody notices.
2. ``withheld == 0``, which is only true while the declared set names no
   hygiene-blocked toolset. The anti-vacuity arm below declares ``kanban`` /
   ``feishu_*`` and asserts all 17 come BACK, so the zero is a property of the
   declaration and not of a broken counter.
3. ``requirement_failures == []`` for an ADMITTED server (R-S0a-4), with the
   denial arm still speaking.
"""

from __future__ import annotations

import textwrap

import pytest

from agent_runtime.store import clear_parse_cache
from agent_runtime.chat_tools import declared_lane_toolsets, effective_toolsets
from agent_runtime.chat_tools.tool_visibility import ToolVisibilityOptions, resolve_tool_visibility
from tests.agent_runtime.persona_samples import sample_personas

pytestmark = pytest.mark.gate


HARNESS_CORE_MEMBERS = [
    "agent_chat", "board", "clarify", "delegation", "terminal", "file",
    "web", "browser", "browser-cdp", "browser-use", "skills", "memory", "todo",
    "session_search", "vision", "code_execution", "course",
]
# S2b added ``agent_chat_installs`` to the ``agent_chat`` toolset, which
# ``harness_core`` includes by NAME — so the count moved without an edit to the
# member list, which is exactly what that ratchet is for. Both numbers are
# RE-MEASURED and not adjusted: 44 tools, and the token estimate the live
# resolver reports for the declared set on this build. HQ1 moved it to 45.
# Upstream v0.22.2 (2026-10-15 release merge) folded the five ``browser_vault_*``
# tools into one ``browser_vault`` action tool: 45 -> 41, re-measured.
# RT-COURSE-PERSONA-TOOLS (2026-10-26, plan course-turn-credential-2026-10-25 §2.4): the ``course`` toolset
# joins harness_core with course_checkout / course_commit / course_pull_request: 41 -> 44, re-measured.
# Upstream v0.23.1 (2026-11-10 release merge, 68500d9ff9) deleted the ten built-in browser_* tools
# (navigate/snapshot/click/type/scroll/back/press/get_images/vision/console); ``browser`` keeps only
# browser_vault: 44 -> 34, re-measured.
# FH-HARNESS-CORE-BROWSER-AFTER-V0231 (RULED owner 2026-11-10): ``browser-use`` joins harness_core so
# personas keep a browser through its successor ``browser_exec``: 34 -> 35, re-measured.
# RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE (2026-11-20, review w1118a.53 D8, owner "it needs a first class
# row"): ``agent_add_instance`` joins ``agent_chat``, so a lead agent staffs a wave without its terminal:
# 35 -> 36, re-measured.
# RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS (RULED owner 2026-12-20, "lets make it
# a tool then so it can work on mobile"): ``work_row``, the agent's row tool, joins ``board``: 36 -> 37, re-measured.
# Mission Board deletion (RT-END-THE-MISSION-BOARD-IS-DELETED-WHOLE): ``board_card_add`` / ``board_cards`` leave
# the ``board`` toolset: 37 -> 35, re-measured.
# The chat live log's deletion (RT-END-THE-CHAT-LIVE-LOG-IS-DELETED-WHOLE): ``agent_chat_log_path`` goes: 35 -> 34.
DECLARED_TOOL_COUNT = 34
# Upstream's canonical tool names and refreshed manifest: same 44 declared
# tools, measured name/schema estimate +13 tokens (1177 -> 1190).
# HQ1 (2026-10-01) added ``harness_query`` to ``agent_chat``: 45 tools,
# re-measured 1190 -> 1217 (+27), the price of retiring a 907 KB snapshot
# call from every lookup turn.
# Lane h-prompt-tools S0 (2026-10-05): the figure is MEASURED now — each tool's
# registered schema as the wire carries it, chars/4 — where it was a names-only
# envelope (~12 tokens a tool). Same 45 tools: 1217 -> 13372, the number the
# envelope hid (the recorded first request carried ~16.6k tokens of tools[]).
# Lane h-prompt-brief (2026-10-05): every wire description collapsed to one line,
# parameters whole: 13372 -> 10183.
# Lane relay-detach (2026-10-08): ``agent_chat_send.wait`` rewritten to carry the
# in-turn auto-detach rule in fewer words than it had: 10183 -> 10168 (-15).
# Upstream v0.21.6 (2026-10-09): ``terminal``'s ``heartbeat`` parameter gained
# "Ignored on foreground commands.": 10168 -> 10176 (+8), all in ``terminal``.
# Runtime-queue L2.17 (owner ruling 2026-10-10, c7073e8ace9 via land-w1015b):
# collapsed tools' per-parameter prose rides as its first sentence, the rest
# behind tool_describe: 10176 -> 8380 (-1796). Re-measured at the landing.
# Upstream v0.22.2 (2026-10-15 release merge): five ``browser_vault_*`` schemas became
# one ``browser_vault`` action tool; the v0.22.2 schemas re-measured: 8380 -> 7792 (-588).
# RT-COURSE-PERSONA-TOOLS (2026-10-26): the three course tools' schemas, re-measured: 7792 -> 8205 (+413).
# They are deferrable (a non-core toolset), so a turn with tool search active carries them as listing rows.
# Upstream v0.23.1 (2026-11-10): the ten browser_* schemas leave and upstream rewrote several kept
# tools' descriptions (terminal, web_search, clarify, skill_view, session_search, process_manage, the
# CDP pair), re-measured: 8205 -> 7244 (-961); the catalog-length lead sentences on nine fork tool
# descriptions (v0.23.1 tool_search 80-char rule): 7244 -> 6988.
# FH-HARNESS-CORE-BROWSER-AFTER-V0231 (2026-11-10): ``browser_exec``'s schema joins, re-measured: 6988 -> 7163.
# RT-A-LEADS-STOP-TO-A-BUSY-HELPER-COMES-BACK-AS-WORK-FAILED (2026-11-20): ``agent_chat_dispatches`` takes
# ``cancel`` (a lead stops its own running dispatch), re-measured: 7163 -> 7191.
# RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE (2026-11-20): ``agent_add_instance``'s schema joins, re-measured: 7191 -> 7323.
# Upstream v0.23.6 (2026-12-03 release merge): upstream rewrote eight kept tools' schemas (browser_exec,
# clarify, read_file, search_files, session_search, skill_manage, terminal, web_search), re-measured: 7323 -> 7359.
# RT-FU-AN-AGENT-LOOKING-FOR-WHO-TO-MESSAGE-SEES-THE-AGENTS-ON-YOUR-PAIRED-MACHINES (2026-12-04):
# ``agent_chat_threads`` takes ``machine`` (a paired machine's cached agents), re-measured: 7359 -> 7399.
# RT-FU-AN-AGENT-REQUEST-REACHES-ITS-TARGET-BY-ONE-ROUTE-FROM-THE-ADDRESS (2026-12-04): ``agent_chat_send``'s
# ``persona_id`` becomes ``target`` (an address or a local name), its lead sentences shorter, re-measured: 7399 -> 7393.
# RT-FU-AN-AGENT-REQUEST-THAT-WAITS-WAITS-FOR-THE-TARGETS-OWN-TURN-ON-ITS-OWN-SERVE (2026-12-04): ``agent_chat_send``
# loses ``wait`` (every request is sent at once, owner ruling), re-measured: 7393 -> 7334.
# The rule for this pin (owner 2026-12-04, "depends if its a necessary feature i authorize it may raise otherwise
# ideally it should try to shrink"): it rises only for a feature the owner authorized that needs the tokens; every
# other change tries to shrink it.
# RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS (RULED owner 2026-12-20): the agent's
# row tool ``work_row`` joins ``board`` (an authorized feature; its schema written short), re-measured: 7334 -> 7568.
# The Mission Board deletion drops its two tools, re-measured: 7568 -> 7319.
# The chat live log's deletion drops ``agent_chat_log_path`` and ``agent_chat_open`` gains ``before`` and ``query``
# (RT-END-THE-CHAT-LIVE-LOG-IS-DELETED-WHOLE, the row's done-when), re-measured: 7319 -> 7236.
DECLARED_TOKEN_ESTIMATE = 7236
MISSION_PERSONAS = ("neko_supervisor", "dev", "backend_dev", "qa")


@pytest.fixture
def declaring_profile(bundled_persona_profiles):
    """Write a profile's ``toolsets:`` and hand back the personas bound to it."""

    from hermes_cli.profiles import get_profile_dir

    def _write(body: str, *, profile: str) -> None:
        home = get_profile_dir(profile)
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.yaml").write_text(textwrap.dedent(body), encoding="utf-8")
        clear_parse_cache()

    return _write


def _persona(persona_id: str):
    return next(p for p in sample_personas() if p.id == persona_id)


def _preview(persona, **options):
    # The plugin tools (``skill_search``) register into the ACTIVE home's scope; each test
    # runs in a fresh home, so discover for it, as the inventory emitter does — the measured
    # token figure counts a tool only when its schema is registered.
    from hermes_cli.plugins import discover_plugins

    discover_plugins()
    return resolve_tool_visibility(
        persona, ToolVisibilityOptions(permission_mode="unbounded", permission_source="test", **options)
    )


# ── 1. the pinned surface ────────────────────────────────────────────────────


@pytest.mark.parametrize("persona_id", MISSION_PERSONAS)
def test_every_mission_persona_resolves_the_same_declared_count(persona_id):
    persona = _persona(persona_id)

    preview = _preview(persona)

    assert preview["effective_toolsets"] == HARNESS_CORE_MEMBERS
    assert preview["configured_toolsets"] == HARNESS_CORE_MEMBERS
    assert preview["final_tool_count"] == DECLARED_TOOL_COUNT
    assert preview["model_tool_tokens"] == DECLARED_TOKEN_ESTIMATE
    assert preview["availability_counts"]["withheld"] == 0
    assert preview["withheld_tools"] == []
    assert preview["requirement_failures"] == []


@pytest.mark.parametrize("persona_id", MISSION_PERSONAS)
def test_the_declaration_is_the_lane_default_and_says_so(persona_id):
    declaration = declared_lane_toolsets(_persona(persona_id))

    assert declaration.declared == ("harness_core",)
    assert declaration.source in {"lane_default", "profile_unresolved"}


def test_the_fork_lanes_and_the_conversational_core_are_all_callable():
    """The count alone would pass with 43 of the wrong tools."""

    final = set(_preview(_persona("neko_supervisor"))["final_model_tools"])

    assert {
        "agent_chat_threads", "agent_chat_send", "agent_chat_open",
        "agent_chat_dispatches",
        "work_row", "clarify", "delegate_task",
        "terminal", "read_file", "write_file", "patch", "search_files",
        "web_search", "session_search", "skill_search", "vision_analyze",
        "execute_code", "memory", "todo_list",
    } <= final


def test_no_hygiene_name_is_even_a_candidate_any_more():
    """Before A1 these 17 were withheld on EVERY turn — resolved as candidates by
    ``all_registered_toolsets()`` and then blocked. Now they are not declared."""

    from agent_runtime.chat_tools import REGISTRY_HYGIENE_BLOCKED_TOOLS

    preview = _preview(_persona("qa"))

    assert not (set(preview["persona_candidate_tools"]) & REGISTRY_HYGIENE_BLOCKED_TOOLS)
    assert not (set(preview["final_model_tools"]) & REGISTRY_HYGIENE_BLOCKED_TOOLS)


# ── 2. the declaration decides — both directions ─────────────────────────────


def test_an_explicit_harness_core_declaration_is_the_same_43(declaring_profile):
    declaring_profile("toolsets:\n  - harness_core\n", profile="gpt-launcher")


    preview = _preview(_persona("dev"))

    assert preview["toolset_declaration"]["source"] == "profile_config"
    assert preview["final_tool_count"] == DECLARED_TOOL_COUNT
    assert preview["availability_counts"]["withheld"] == 0


def test_a_declaration_that_names_the_hygiene_toolsets_brings_the_17_back(
    declaring_profile,
):
    """THE anti-vacuity arm for ``withheld == 0``.

    The zero is a property of WHAT IS DECLARED, not of a counter that stopped
    counting: name ``kanban`` / ``feishu_*`` and all 17 are candidates again and
    all 17 are withheld, exactly as they were on every turn before A1. The red an
    operator would see here is a diff against 0, which is the cue to fix the
    declaration.
    """

    from agent_runtime.chat_tools import REGISTRY_HYGIENE_BLOCKED_TOOLS

    declaring_profile(
        """
        toolsets:
          - harness_core
          - kanban
          - feishu_doc
          - feishu_drive
        """,
        profile="gpt-launcher",
    )

    preview = _preview(_persona("dev"))

    assert preview["toolset_declaration"]["source"] == "profile_config"
    assert preview["availability_counts"]["withheld"] == len(REGISTRY_HYGIENE_BLOCKED_TOOLS)
    assert {entry["name"] for entry in preview["withheld_tools"]} == REGISTRY_HYGIENE_BLOCKED_TOOLS
    assert preview["final_tool_count"] == DECLARED_TOOL_COUNT  # none of them SHIP
    assert {entry["reason"] for entry in preview["withheld_tools"]} == {"registry_hygiene"}


def test_an_opt_in_integration_is_added_by_name_and_counted(declaring_profile):
    """The documented escape hatch (plan §5): a persona that wants a non-core
    toolset back writes it beside the bundle, and the count moves visibly."""

    declaring_profile(
        """
        toolsets:
          - harness_core
          - discord
        """,
        profile="gpt-launcher",
    )

    preview = _preview(_persona("dev"))

    assert preview["effective_toolsets"] == HARNESS_CORE_MEMBERS + ["discord"]
    from tools.toolsets import resolve_toolset
    assert preview["final_tool_count"] == DECLARED_TOOL_COUNT + len(resolve_toolset("discord"))


def test_a_static_bundle_declaration_resolves_by_registry_membership(declaring_profile):
    """A LIMIT of this preview, pinned so it is not mistaken for a promise.

    ``harness_core`` is composed of toolset NAMES on purpose. The preview counts
    tools by REGISTRY membership (``_tool_names_for_toolsets`` walks
    ``registry.get_all_tool_names()`` and asks each tool which toolset it was
    registered into), while a turn resolves tool NAMES through
    ``resolve_toolset`` (static list ∪ registry). For a bundle whose members are
    a static TOOL list — ``hermes-cli``, ``coding`` — those two lenses disagree:
    no tool is registered under the name ``hermes-cli``, so the preview sees 0
    where a turn would ship 62. Naming member TOOLSETS is what makes the two
    lenses agree at 43 for the declaration this stage ships; an operator who
    declares a static bundle instead gets an under-reporting preview, which is a
    row for whoever unifies the two resolvers, not a thing this stage fixed.
    """

    from tools.toolsets import resolve_toolset

    declaring_profile(
        """
        toolsets:
          - hermes-cli
          - discord
        """,
        profile="gpt-launcher",
    )

    preview = _preview(_persona("dev"))

    assert preview["toolset_declaration"]["source"] == "profile_config"
    # discord only, by registry membership (spotify left core for its catalog plugin in
    # upstream v0.21.7; the count comes from the registry, never a frozen literal).
    assert preview["final_tool_count"] == len(resolve_toolset("discord"))
    # Upstream consolidated preview tools and renamed process/todo. Assert the
    # useful members rather than freezing an unrelated total tool count.
    assert {"terminal", "process_manage", "todo_list"} <= set(
        resolve_toolset("hermes-cli")
    )


def test_the_bounded_cost_policy_still_cuts_the_declared_set(bounded_chat_session):
    """The expansion to member NAMES is what keeps this working: a lane handed
    ``["harness_core"]`` unexpanded would slip past a policy that drops
    ``browser`` by name, and the bounded tier would silently widen."""

    from agent_runtime.chat_tools import chat_lane_bundle as CLB

    neko = _persona("neko_supervisor")
    enabled = CLB._enabled_toolsets_for_chat(neko, session_id=bounded_chat_session(neko.id))

    assert not {"browser", "vision", "code_execution", "file", "terminal"} & set(enabled)
    assert {"agent_chat", "board", "session_search", "skills"} <= set(enabled)


def test_the_chokepoint_and_the_preview_agree_on_the_final_tool_list():
    """The T9b parity property, re-asserted on the new authority.

    ``apply_chat_lane_tool_scope`` threads the REAL chat-lane resolution onto the
    preview so ``final_model_tools`` is byte-identical to the schema the turn
    ships. Two lenses reach the tools differently — the chat lane resolves by
    tool name through ``resolve_toolset``, the preview by registry membership —
    which is exactly why ``browser-cdp`` is a named member of ``harness_core``.
    """

    from agent_runtime.chat_tools.chat_lane_bundle import apply_chat_lane_tool_scope

    persona = _persona("dev")
    options = ToolVisibilityOptions(permission_mode="unbounded", permission_source="test")
    apply_chat_lane_tool_scope(persona, options, session_id="chat-parity")

    scoped = resolve_tool_visibility(persona, options)
    plain = _preview(persona)

    assert scoped["final_model_tools"] == plain["final_model_tools"]
    assert scoped["final_tool_count"] == DECLARED_TOOL_COUNT
    assert options.enabled_toolsets == effective_toolsets(persona)


# ── 3. admitted is not a failure (R-S0a-4) ───────────────────────────────────


_ADMITTING_PROFILE = """
toolsets:
  - harness_core
mcp_servers:
  launcher_qa:
    command: stagec_qa_mcp_server.exe
    args: ["--stdio"]
"""


@pytest.fixture
def admission_enabled_root(tmp_path, monkeypatch, declaring_profile):
    """Turn the admission flag on in a hermetic ROOT config."""

    root = tmp_path / "hermes-root"
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.yaml").write_text(
        textwrap.dedent(
            """
            agent_runtime:
              mcp_admission:
                enabled: true
            """
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("HERMES_HOME", str(root))
    declaring_profile(_ADMITTING_PROFILE, profile="qa")
    clear_parse_cache()
    return root


def test_an_admitted_server_is_reported_not_failed(admission_enabled_root):
    preview = _preview(_persona("qa"))

    assert preview["requirement_failures"] == []
    assert preview["admitted_mcp_servers"] == ["launcher_qa"]
    assert preview["final_tool_count"] == DECLARED_TOOL_COUNT


def test_a_denied_server_still_reports_its_denial(admission_enabled_root, monkeypatch):
    """ANTI-VACUITY: the zero above must come from admission, not from a
    requirement-failure lane that stopped speaking."""

    from agent_runtime.chat_tools import tool_visibility as TV
    from agent_runtime.mcp.admission.outcomes import McpAdmissionDenial

    real = TV.resolve_mcp_admission

    def _denied(persona, **kwargs):
        import dataclasses

        admission = real(persona, **kwargs)
        return dataclasses.replace(
            admission,
            server_names=(),
            denied=(
                McpAdmissionDenial(
                    server="launcher_qa",
                    code="mcp_admission_timeout",
                    summary="registration exceeded its budget",
                    fix_hint="retry the turn",
                ),
            ),
        )

    monkeypatch.setattr(TV, "resolve_mcp_admission", _denied)

    preview = _preview(_persona("qa"))

    assert [row["code"] for row in preview["requirement_failures"]] == [
        "mcp_admission_timeout"
    ]
    assert preview["admitted_mcp_servers"] == []


def test_admission_disabled_leaves_the_key_empty_and_the_r0_rows_intact(
    declaring_profile,
):
    """The flag-off path — the default — must not change what R0 reported."""

    declaring_profile(_ADMITTING_PROFILE, profile="qa")

    preview = _preview(_persona("qa"))

    assert preview["admitted_mcp_servers"] == []
    assert [row["code"] for row in preview["requirement_failures"]] == [
        "mcp_not_registered_on_lane"
    ]
