"""What an agent's chat is told about who it is, how to act and whose rules win."""

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


from tests.agent_runtime.persona_samples import sample_personas


@pytest.fixture(autouse=True)
def _bundled_profiles_exist(bundled_persona_profiles):
    """The sample agents' own profiles are on disk."""

    return bundled_persona_profiles


def test_clarify_enabled_and_unblocked_on_chat_lane_but_blocked_on_runs():
    from agent_runtime.chat_tools.chat_lane_bundle import (
        _blocked_tool_names_for_chat,
        _enabled_toolsets_for_chat,
    )
    from agent_runtime.chat_tools import blocked_tool_names

    personas = {p.id: p for p in sample_personas()}
    for pid in ("neko_supervisor", "dev", "qa"):
        persona = personas[pid]
        # Chat lane: clarify toolset is offered and the tool is not blocked, so
        # the non-blocking clarify bridge can record a question.
        assert "clarify" in _enabled_toolsets_for_chat(persona, session_id=None)
        assert "clarify" not in _blocked_tool_names_for_chat(persona, session_id=None)
        # Autonomous run lane still blocks clarify — no interactive answer there.
        assert "clarify" in blocked_tool_names()


def test_mission_chat_surface_message_always_carries_operative_rules():
    from agent_runtime.turn_context import mission_chat_identity_prompt, mission_chat_operative_rules
    from agent_runtime.turn_run import mission_chat_surface_message

    neko = next(persona for persona in sample_personas() if persona.id == "neko_supervisor")

    # Blank operator surface still injects the identity block THEN the operative
    # rules (so the "you are <persona>" hat and the anti-fabrication invariant
    # both hold on the default operator channel).
    identity = mission_chat_identity_prompt(neko)
    rules = mission_chat_operative_rules()
    assert mission_chat_surface_message(neko) == identity + "\n\n" + rules
    # Identity comes first; rules follow.
    assert mission_chat_surface_message(neko).startswith(identity)
    assert "Never fabricate" in mission_chat_surface_message(neko)
    # Ambiguous-order clarify norm rides the always-injected operative rules,
    # and names the clarify tool + the answer-threads-back contract.
    assert "use the `clarify` tool to ask before acting" in rules
    assert "answer arrives as their next message" in rules
    # Relay lane: answer a briefed agent's clarify instead of dropping/guessing.
    assert "answer it by sending the choice back" in rules

    workspace_composed = mission_chat_surface_message(
        neko,
        workspace_agents_content="# Selected workspace\nUse its conventions.",
    )
    assert "operator-selected AGENTS.md" in workspace_composed
    assert workspace_composed.endswith("Use its conventions.")


def test_mission_chat_ack_is_the_first_hard_rule():
    # §7 acknowledge-before-acting promotion: the ack requirement is the FIRST
    # bullet of the operative rules and phrased as a hard requirement, so a
    # model that skims the rules still meets it before its first tool call.
    from agent_runtime.turn_context import mission_chat_operative_rules

    rules = mission_chat_operative_rules()
    bullets = [line for line in rules.splitlines() if line.startswith("- ")]
    assert bullets, "operative rules must be a bulleted list"
    first = bullets[0]
    assert "HARD RULE" in first
    assert "before your first tool call" in first
    assert "never open a turn with a silent tool call" in first


def test_mission_chat_operative_rules_treat_a_clear_order_as_the_go_ahead():
    # 2026-08-03 live regression: told to message the agents it steers, Neko
    # ended its turn on a bare "Waiting for your go-ahead before I send the
    # messages." — no tool calls, no plan restated, and NO harness approval gate
    # involved (verified in logs; the pause was entirely model-side). Two halves
    # must survive here: a clear non-destructive order is itself the go-ahead,
    # and any pause that IS earned has to restate a concrete plan — so a bare
    # hold is never the shape of a compliant turn. The ack rule stays first.
    from agent_runtime.turn_context import mission_chat_operative_rules

    rules = mission_chat_operative_rules()
    bullets = [line for line in rules.splitlines() if line.startswith("- ")]
    assert "HARD RULE" in bullets[0], "the acknowledge-before-acting rule must remain first"

    go_ahead = next((line for line in bullets if "IS the go-ahead" in line), None)
    assert go_ahead is not None, "operative rules must name a clear order as the go-ahead"
    assert "SAME turn" in go_ahead
    assert "Never end a turn asking permission" in go_ahead
    # The pause is carved out to the two cases that earn it — not to side effects.
    assert "destructive or irreversible" in go_ahead
    assert "`clarify`" in go_ahead

    restate = next((line for line in bullets if "waiting for your go-ahead" in line), None)
    assert restate is not None, "a pause must be required to restate its concrete plan"
    assert "state " in restate and "concretely" in restate
    assert "never acceptable" in restate

    # The clarify bullet must not read as a blanket "on this channel, ask" license.
    clarify = next(
        line for line in bullets if "use the `clarify` tool to ask before acting" in line
    )
    assert "here, ask." not in clarify
    assert "never for permission to carry out a clear order" in clarify


def test_mission_chat_operative_rules_own_the_confirm_back_scope():
    # The confirm-back the operator actually wants, stated HERE because this is
    # the single authority for it. Two halves, and both have drawn blood:
    #   * the pause has a third earned case beyond destructive/ambiguous — a
    #     technical or multi-step task where the agent filled in a detail the
    #     operator never stated. Its purpose is to prove COMPREHENSION, so it
    #     restates the plan; it is not a permission request.
    #   * a complete, unambiguous instruction is NOT that case even when it has
    #     side effects. Relaying a dictated one-liner behind a "go ahead?" is
    #     the friction that started this (2026-08-10 operator report).
    from agent_runtime.turn_context import mission_chat_operative_rules

    rules = mission_chat_operative_rules()
    bullets = [line for line in rules.splitlines() if line.startswith("- ")]
    assert "HARD RULE" in bullets[0], "the acknowledge-before-acting rule must remain first"

    go_ahead = next(line for line in bullets if "IS the go-ahead" in line)

    # The pause and its three earned cases.
    assert "exactly three cases" in go_ahead
    assert "destructive or irreversible" in go_ahead
    assert "technical or multi-step task" in go_ahead
    assert "substantive detail the operator did not state" in go_ahead
    # ...and what that third pause is FOR. Without this the rule reads as a
    # permission gate again, which is the behavior being retired.
    assert "prove you UNDERSTOOD the task" in go_ahead
    assert "never a permission request" in go_ahead

    # The act-directly carve-out, with the two shapes the operator named.
    assert "complete and unambiguous on its face" in go_ahead
    assert "relaying a message the operator dictated" in go_ahead
    assert "a new target they named" in go_ahead
    assert "never needs confirmation either" in go_ahead

    # A briefed agent is not on the operator channel; the brief authorizes it.
    assert "that brief is your authorization" in go_ahead


def test_operator_channel_permission_policy_has_exactly_one_layer():
    # SINGLE-AUTHORITY pin. The operator-channel system message is composed from
    # runtime-owned parts; only the operative rules may define confirm /
    # permission / go-ahead behavior. A future edit that teaches the identity
    # hat (or any sibling layer) its own permission rule reintroduces the
    # 2026-08-10 two-rules-one-prompt defect, so it fails here.
    from agent_runtime.turn_context import mission_chat_identity_prompt, mission_chat_operative_rules

    neko = next(persona for persona in sample_personas() if persona.id == "neko_supervisor")
    vocabulary = ("go-ahead", "go ahead", "permission", "confirmation", "approval")

    rules = mission_chat_operative_rules()
    assert [word for word in vocabulary if word in rules], (
        "the operative rules must be the layer that DOES define this policy — "
        "if this fails the pin below is vacuous"
    )

    identity = mission_chat_identity_prompt(neko)
    leaked = [word for word in vocabulary if word in identity.lower()]
    assert not leaked, (
        "the runtime identity layer must not define operator-channel permission "
        f"policy; that belongs to mission_chat_operative_rules() alone: {leaked}"
    )


def test_workspace_agents_may_not_redefine_operator_channel_policy():
    # The 2026-08-10 defect, pinned at the seam it actually happened at.
    #
    # The workspace file is ARBITRARY — whatever directory the operator aimed
    # the Mission Control picker at — so this cannot be an allowlist naming one
    # repo's AGENTS.md. The only thing knowable on this side is the boundary,
    # and the preamble states it once, ahead of the body: repo instructions
    # describe the repo and never govern this channel's confirmation behavior.
    from agent_runtime.turn_context import MISSION_CHAT_WORKSPACE_AGENTS_PREAMBLE, mission_chat_operative_rules
    from agent_runtime.turn_run import mission_chat_surface_message

    neko = next(persona for persona in sample_personas() if persona.id == "neko_supervisor")

    # A workspace file shaped exactly like the one that actually shipped.
    hostile = (
        "# SomeRepo\n\n"
        "Before dispatching work to other agents, send one short message and "
        "WAIT for Tony's go-ahead — his reply is the approval."
    )
    composed = mission_chat_surface_message(neko, workspace_agents_content=hostile)

    # Non-vacuity: the workspace body really is injected. If a future change
    # dropped it, every assertion below would pass for the wrong reason.
    assert "WAIT for Tony's go-ahead" in composed

    scope_sentence = (
        "wherever they touch confirmation, permission, or go-ahead behavior, the "
        "Mission Control operator-chat rules above are authoritative and win"
    )
    assert scope_sentence in composed
    assert scope_sentence in MISSION_CHAT_WORKSPACE_AGENTS_PREAMBLE

    # Ordering is the whole mechanism: the channel's own rules, then the scope
    # statement, then the arbitrary body. A scope statement that landed after
    # the body it scopes would be decoration.
    rules_at = composed.index(mission_chat_operative_rules())
    scope_at = composed.index(scope_sentence)
    body_at = composed.index("WAIT for Tony's go-ahead")
    assert rules_at < scope_at < body_at

    # And the boundary is stated even when the workspace file is innocuous —
    # it is a property of the layer, not a reaction to its contents.
    benign = mission_chat_surface_message(
        neko, workspace_agents_content="# SomeRepo\n\nRun the tests with `just test`."
    )
    assert scope_sentence in benign


def test_mission_chat_operative_rules_teach_the_chat_session_verbs():
    # The chat-session verb set is taught in the busy operative-rules prompt (not
    # only the tool schemas): teammates are addressable by @personainst_* handles,
    # and the three thread lanes of agent_chat_send (omit / session_id /
    # new_session) plus the read verbs are spelled out. Rule #1 must STILL be the
    # ack rule — the new bullet may not displace it.
    from agent_runtime.turn_context import mission_chat_operative_rules

    rules = mission_chat_operative_rules()
    bullets = [line for line in rules.splitlines() if line.startswith("- ")]
    assert "HARD RULE" in bullets[0], "the acknowledge-before-acting rule must remain first"

    verbs_bullet = next(
        (line for line in bullets if "agent_chat_threads" in line and "agent_chat_open" in line),
        None,
    )
    assert verbs_bullet is not None, "operative rules must teach the chat-session verb set"
    assert "@personainst_" in verbs_bullet
    assert "new_session" in verbs_bullet
    assert "session_id" in verbs_bullet


def test_mission_chat_operative_rules_route_named_agents_without_creating_goals():
    from agent_runtime.turn_context import mission_chat_operative_rules

    # The RULE, not the paragraph. c2320b73e ("keep normal persona chat
    # task-free") rewrote this bullet to match the code change that made
    # `mission_goal` a per-turn caller opt-in rather than a role capability;
    # pinning the old prose byte-for-byte pinned the wording and said nothing
    # about the instruction actually surviving. These are the two halves that
    # must: route named agents with `agent_chat_send`, and never let ordinary
    # chat work imply goal creation.
    rules = mission_chat_operative_rules()
    routing = next(
        (
            line
            for line in rules.splitlines()
            if line.startswith("- ") and "agent_chat_send" in line and "named agents" in line
        ),
        None,
    )
    assert routing is not None, "operative rules must route named agents to agent_chat_send"
    assert "send, brief, or coordinate named agents" in routing
    assert "never imply goal creation" in routing
    assert "chat-only for every role" in routing


def test_mission_chat_operative_rules_delegate_charsheet_authoring():
    # Owner ruling R-1 = option 1b, DELEGATION (not 1a, "give the supervisor the
    # skill"): docs/agent-runtime-harness/archive/charsheet-turn-efficiency-2026-08-29.md.
    #
    # Measured 2026-08-28 on the fire-imp one-shot: the supervisor drove the
    # whole 8-way pipeline itself, on the expensive model, WITHOUT the authoring
    # skill in context — 27 API calls, 36 tool elements (72% of them
    # rediscovery / environment archaeology / redundant state reads), 1.556M
    # cumulative prompt tokens, 19.7 min — and then shipped a reply carrying
    # ZERO `MEDIA:` and ZERO `CHARSHEET-QA:` lines, costing a whole remediation
    # turn to show the operator the character that was already installed. It had
    # already dispatched the authoring specialist for standby QA in that same
    # turn and then kept the pipeline anyway; the fix is posture, not preloads.
    #
    # Pin the RULE, not the paragraph. Four halves have to survive any rewrite:
    # recognize the ask, dispatch it BY CAPABILITY (never a memorized instance
    # id — the live specimen instance is disposable), relay the receipt lines
    # verbatim, and do not drive the `characters` verbs. Plus the self-exemption:
    # without it this same channel-wide rule would tell the authoring agent to
    # delegate its own job.
    from agent_runtime.turn_context import mission_chat_operative_rules

    rules = mission_chat_operative_rules()
    bullets = [line for line in rules.splitlines() if line.startswith("- ")]
    assert "HARD RULE" in bullets[0], "the acknowledge-before-acting rule must remain first"

    delegation = next(
        (line for line in bullets if "charsheet authoring skill" in line),
        None,
    )
    assert delegation is not None, "operative rules must make charsheet authoring a delegation"

    # 1. Recognize the ask by the operator's own verbs, not one keyword.
    for verb in ("make", "fix", "resume", "add a state", "install"):
        assert verb in delegation, f"the authoring ask must be recognizable by {verb!r}"
    assert "sprite sheet" in delegation

    # 2. Dispatch by capability, through the machinery that already exists. A
    #    persona id or an @personainst_ id baked into the prompt would rot the
    #    moment the operator places a different authoring agent.
    assert "agent_chat_send" in delegation
    assert "carries the charsheet authoring skill" in delegation
    assert "chara_a2" not in rules, "the rules must not hardcode the live specimen instance"
    assert "personainst_chara" not in rules

    # 3. The receipts ARE the deliverable, and they pass through untouched.
    assert "MEDIA:" in delegation
    assert "CHARSHEET-QA:" in delegation
    assert "verbatim" in delegation

    # 4. Don't drive the pipeline yourself...
    assert "hermes harness characters" in delegation
    # ...unless you are the one holding the skill.
    assert "you are that specialist" in delegation

    # The verbatim-relay half must land BEFORE the image-line carve-out it
    # leans on, or the cross-reference points backwards.
    media_carveout = next(line for line in bullets if "One carve-out to that" in line)
    assert rules.index(delegation) < rules.index(media_carveout)


def test_mission_chat_operative_rules_preserve_media_lines_verbatim():
    # A MEDIA:<path> line standing alone is a DECLARATION the operator console
    # renders as a titled image card. The two failure modes are NOT the same:
    # backticking or fencing that line un-declares it and nothing paints at all,
    # while retyping the path loose in a sentence still previews the image and
    # merely demotes it (untitled, raw path left in the prose). The rules must
    # teach the verbatim relay AND a WHY that survives contact with the console —
    # a lead who watches a backticked path render fine must not catch the rule
    # overstating its own mechanism, because that discredits it exactly where it
    # is right. It must also read as the explicit carve-out to the clean-prose
    # rule that precedes it (not as a competing instruction).
    from agent_runtime.turn_context import mission_chat_operative_rules

    rules = mission_chat_operative_rules()
    bullets = [line for line in rules.splitlines() if line.startswith("- ")]

    # Select the carve-out by its own opening, not by "MEDIA:" alone: the
    # charsheet delegation bullet above also names MEDIA:/CHARSHEET-QA: when it
    # tells the relay what to pass through, so a bare substring match now picks
    # the wrong bullet.
    media_bullet = next((line for line in bullets if "One carve-out to that" in line), None)
    assert media_bullet is not None, "operative rules must teach the MEDIA-verbatim relay"
    assert "MEDIA:" in media_bullet
    assert "VERBATIM" in media_bullet
    assert "never wrap it in backticks or a code fence" in media_bullet
    assert "bare absolute screenshot path" in media_bullet

    # The WHY ships with the rule — a rule without its reason gets rationalized away.
    assert "WHY:" in media_bullet
    # ...and it names both outcomes honestly rather than collapsing them into
    # "any rewrap loses the image", which is checkably false for a bare path.
    assert "un-declares it" in media_bullet
    assert "NOTHING renders" in media_bullet
    assert "still previews" in media_bullet

    # The rule must not demonstrate the form it forbids. Models imitate exemplar
    # surface forms, so the bullet that bans backticking a MEDIA line carries no
    # backticks of its own — the placeholder is plain prose.
    assert "`" not in media_bullet, "the MEDIA rule must not model the formatting it forbids"

    # It is the carve-out to the clean-prose bullet, so it must follow it.
    prose_index = next(
        i for i, line in enumerate(bullets) if "Keep replies as clean teammate prose" in line
    )
    assert bullets.index(media_bullet) == prose_index + 1


def test_persona_soul_overlay_layers_between_identity_and_rules(tmp_path, monkeypatch):
    # A profile-backed persona reads its SOUL.md from ITS OWN profile home and
    # layers it — after the identity hat, before the operative rules on the
    # mission-chat surface.
    from dataclasses import replace

    from agent_runtime.turn_context import mission_chat_prompts as prompts
    from agent_runtime.turn_run import persona_runtime as pr

    profile_home = tmp_path / "profiles" / "neko"
    profile_home.mkdir(parents=True)
    (profile_home / "SOUL.md").write_text(
        "You are Neko, the Mission Lead — test soul.\n"
        "- Before your first tool call in any turn, tell Tony what you're about to do.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        prompts, "_persona_profile_home", lambda name: profile_home if name == "neko" else None
    )

    neko = next(persona for persona in sample_personas() if persona.id == "neko_supervisor")
    souled = replace(neko, hermes_profile="neko")

    composed = pr.mission_chat_surface_message(souled)
    identity = prompts.mission_chat_identity_prompt(souled)
    rules = prompts.mission_chat_operative_rules()
    soul_marker = "You are Neko, the Mission Lead — test soul."
    ack_habit = "Before your first tool call in any turn"
    assert soul_marker in composed
    assert ack_habit in composed
    assert composed.index(identity[:60]) < composed.index(soul_marker) < composed.index(
        "Mission Control operator-chat rules"
    )
    # The rules still ride after the soul — soul shapes voice, never displaces
    # the surface invariants.
    assert rules in composed

    # A profile with no SOUL.md degrades to no soul, never an error.
    (profile_home / "SOUL.md").unlink()
    assert (
        pr.mission_chat_surface_message(souled)
        == prompts.mission_chat_identity_prompt(souled) + "\n\n" + rules
    )


def test_a_turn_reads_the_agents_prompt_from_its_profile_soul(tmp_path, monkeypatch):
    # The prompt is held once, by the profile: a stray persona-prompt file in the
    # profile home is never read.
    from dataclasses import replace

    from agent_runtime.turn_context import mission_chat_prompts as prompts

    home = tmp_path / "profiles" / "neko"
    (home / "personas").mkdir(parents=True)
    (home / "SOUL.md").write_text("profile soul", encoding="utf-8")
    (home / "personas" / "soul-overlay.md").write_text("overlay", encoding="utf-8")
    monkeypatch.setattr(prompts, "_persona_profile_home", lambda name: home if name == "neko" else None)

    neko = next(persona for persona in sample_personas() if persona.id == "neko_supervisor")
    assert prompts.mission_chat_soul_overlay(replace(neko, hermes_profile="neko")) == "profile soul"


def test_profile_backed_soul_never_falls_through_to_operator_home(tmp_path, monkeypatch):
    # Identity-leak guard: when a profile-backed persona's soul misses, a bare
    # `SOUL.md` path must NOT resolve to the OPERATOR profile's SOUL.md via the
    # operator-home fallback (that would put Alice's soul on Neko).
    from dataclasses import replace

    from agent_runtime.turn_context import mission_chat_prompts as prompts
    from agent_runtime.turn_run import persona_runtime as pr

    operator_home = tmp_path / "profiles" / "alice"
    operator_home.mkdir(parents=True)
    (operator_home / "SOUL.md").write_text("OPERATOR SOUL — must not leak", encoding="utf-8")
    monkeypatch.setattr(prompts, "get_hermes_home", lambda: operator_home)
    monkeypatch.setattr(prompts, "_persona_profile_home", lambda name: None)

    neko = next(persona for persona in sample_personas() if persona.id == "neko_supervisor")
    souled = replace(neko, hermes_profile="neko")
    composed = pr.mission_chat_surface_message(souled)
    assert "OPERATOR SOUL" not in composed

    # A persona WITHOUT a bound profile has no soul either.
    unbound = replace(neko, hermes_profile=None)
    assert "OPERATOR SOUL" not in pr.mission_chat_surface_message(unbound)


def test_mission_chat_identity_prompt_names_persona_and_forbids_self_relay():
    # Root-cause guard for the "Neko messages itself" incident: the isolated
    # chat lane does not load the profile SOUL, so this block is the ONLY place
    # the model learns which persona it is. It must name the persona, name the
    # persona id (so a self-directed agent_chat_send is recognizable), and
    # forbid relaying to itself.
    from agent_runtime.turn_context import mission_chat_identity_prompt

    neko = next(persona for persona in sample_personas() if persona.id == "neko_supervisor")
    identity = mission_chat_identity_prompt(neko)

    assert "You are Neko Mission Lead" in identity
    assert "`neko_supervisor`" in identity
    assert "agent_chat_send" in identity
    assert "that persona is you" in identity
    assert "already the persona speaking in this channel" in identity
    # No leaked Alice-identity / third-person "deploy Neko" framing.
    assert "Alice" not in identity
    assert "catgirl" not in identity.lower()


def test_mission_chat_behavior_is_role_agnostic_and_profile_owned():
    """Changing only the legacy role label cannot change prompt bytes.

    Identity still names the selected instance, while behavioral voice comes
    only from the profile-owned SOUL/config layers.
    """

    from dataclasses import replace

    from agent_runtime.turn_run import mission_chat_surface_message

    base = next(persona for persona in sample_personas() if persona.id == "qa")
    custom = replace(base, role="operator_authored_custom_role")
    dev_labeled = replace(base, role="dev")

    custom_prompt = mission_chat_surface_message(custom)
    assert custom_prompt == mission_chat_surface_message(dev_labeled)
    assert "quality gate" not in custom_prompt.lower()
    assert "senior engineer" not in custom_prompt.lower()
    assert "chief-of-staff" not in custom_prompt.lower()


def test_profile_role_sentinel_resolves_to_supervisor_capabilities():
    # A synthetic operator-channel persona built from a raw Hermes profile carries
    # the "profile" role sentinel. It must resolve down to its own configured toolsets.
    from agent_runtime.chat_tools import effective_toolsets
    from agent_runtime.vocabulary import AgentPersona, persona_role

    profile = AgentPersona(
        id="profile_alice",
        display_name="Alice Agent",
        role="profile",
        hermes_profile="alice",
    )

    assert persona_role(profile) == "profile"
    # No ceiling intersects anything — and since S0a the lane reads the bound
    # PROFILE's declaration rather than this field, so what has to hold is that
    # the sentinel role resolves and the declaration answers for it.
    from agent_runtime.chat_tools import declared_lane_toolsets

    declaration = declared_lane_toolsets(profile)
    assert declaration.source in {"lane_default", "profile_config", "profile_unresolved"}
    assert effective_toolsets(profile) == list(declaration.toolsets)
