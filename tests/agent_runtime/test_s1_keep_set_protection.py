"""S1 of the mission-lane removal — the protective stage.

Nothing in S1 deletes a feature; every item relocates, extracts, or de-gates
something so the KEEP set survives the deletions in S3-S12. These tests pin the
contracts those later stages will lean on:

1. (retired: the ``TaskStore`` stub, deleted with RT-TASK-STORE-STUB-FATE once
   ``tools/board_tool.py`` (since deleted) stopped importing it),
2. ``promote_profile_to_persona`` at its new home in ``agent_runtime.chat_tools.persona_profiles``,
   still reachable from the upstream import path.

Items 3-5 were the Stage C Python capture extractions, retired in S14 by operator
ruling — see the note below. Item 6 (``_augment_chat_capabilities`` appending
unconditionally) was pinned in ``test_board_agent_tools.py`` (deleted with the board).
"""

from __future__ import annotations





# ── item 2: promote_profile_to_persona re-homed ───────────────────────────


def test_promotion_clones_the_role_template_and_binds_the_profile():
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agent_lifecycle import promote_profile_to_persona
    from agent_runtime.agents import AgentStore

    template = AgentPersona(
        id="qa",
        display_name="QA Agent",
        role="qa",
    )
    store = AgentStore()
    store.save(template)

    persona = promote_profile_to_persona(
        "launcher-qa", slot_role="verifier", personas={"qa": template}, agent_store=store
    )
    # `verifier` maps to the `qa` template via the re-homed _ROLE_TEMPLATE.
    assert persona.id == "launcher-qa"
    assert persona.hermes_profile == "launcher-qa"
    assert persona.role == "qa"
    assert store.get("launcher-qa").hermes_profile == "launcher-qa"


def test_promotion_unknown_role_does_not_clone_an_unrelated_stored_persona():
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agent_lifecycle import promote_profile_to_persona
    from agent_runtime.agents import AgentStore

    store = AgentStore()
    store.save(
        AgentPersona(
            id="qa",
            display_name="QA Agent",
            role="qa",
            repo_scope_label="qa-scope",
        )
    )

    persona = promote_profile_to_persona(
        "fresh-builder", slot_role="builder", agent_store=store
    )

    assert persona.role == "builder"
    assert persona.hermes_profile == "fresh-builder"
    assert persona.repo_scope_label != "qa-scope"
