"""Persona chat history projection, chat delete and the mission-chat transcript seams.

Split from one 5,169-line file so the per-file runner parallelises it
(FH-PREPUSH-TOUCHED-OVER-BUDGET-PERSONA-ASSIGNMENTS); shared helpers live in
``tests/agent_runtime/persona_assignments_helpers.py``.
"""

from __future__ import annotations
from agent_runtime.chat_binding import add_instance, bind_chat


import pytest

from agent_runtime.agents import persona_instances_archive_dir
from agent_runtime.agent_views import persona_instance_summary
from agent_runtime.agents import PersonaInstanceStore
from tests.agent_runtime.persona_samples import save_discovered_profile_persona

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def test_retired_persona_instance_ids_lists_only_retirement_tombstones(
    isolate_agent_runtime_root,
):
    # The bulk listing HC-H2's projection reads must answer the same question the
    # per-id tombstone probe answers, not a wider one: only ``*_retire`` batches
    # are tombstones. A reconcile/prune archive row means something else entirely,
    # and reading it as "retired" would classify a live-lineage id's orphaned
    # session as by-design lifecycle.
    from agent_runtime.agents import retired_persona_instance_ids

    store = PersonaInstanceStore()
    retiring = add_instance(store,
        persona_id="dev",
        placement_id="scene_child_11_agent_2",
        display_name="Dev (11)",
    )
    store.retire(retiring.id, reason="placement deleted")
    reconcile_dir = persona_instances_archive_dir() / "20260809T183345Z_reconcile"
    reconcile_dir.mkdir(parents=True, exist_ok=True)
    (reconcile_dir / "personainst_reconciled_only.json").write_text("{}", encoding="utf-8")

    ids = retired_persona_instance_ids()

    assert retiring.id in ids
    assert "personainst_reconciled_only" not in ids


def test_persona_instance_update_profile_persists_runtime_overrides_only(isolate_agent_runtime_root):
    from agent_runtime.agents.identity.roster import ensure_persisted_personas

    save_discovered_profile_persona("alice")
    store = PersonaInstanceStore()
    instance = bind_chat(store, persona_id="profile_alice", session_id="chat_alice", display_name="Alice Agent")

    updated = store.update_profile(
        instance.id,
        display_name="Alice Mission Lead",
        current_chat_goal="Keep the operator channel warm.",
        goal_id="task_123",
        skills=["local/agent-runtime-harness", "local/technical-writing", "local/technical-writing"],
    )

    assert updated.id == instance.id
    assert updated.persona_id == "profile_alice"
    assert updated.display_name == "Alice Mission Lead"
    assert updated.current_chat_goal == "Keep the operator channel warm."
    assert updated.goal_id == "task_123"
    assert updated.skill_overrides == ["local/agent-runtime-harness", "local/technical-writing"]

    summary = persona_instance_summary(updated, roster=ensure_persisted_personas)
    assert summary["display_name"] == "Alice Mission Lead"
    assert summary["backing_profile"] == "alice"
    assert summary["current_chat_goal"] == "Keep the operator channel warm."
    rows = [
        {"pointer": "local/agent-runtime-harness", "skill": "agent-runtime-harness", "source": "local"},
        {"pointer": "local/technical-writing", "skill": "technical-writing", "source": "local"},
    ]
    assert summary["skills"] == rows
    assert summary["skill_overrides"] == rows
