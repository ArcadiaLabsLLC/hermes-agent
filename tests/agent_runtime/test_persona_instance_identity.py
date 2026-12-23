"""Persona-instance identity: canonical-id chokepoint and chat-binding repair."""

from __future__ import annotations
from agent_runtime.chat_binding import bind_chat


import json

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from hermes_time import now

from agent_runtime.install_roots import roots
from agent_runtime.agents import persona_instances_dir, persona_instance_path
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.vocabulary import canonical_persona_instance_id, persona_instance_id_for
from agent_runtime.agents import identity_aliases_for_rows
from agent_runtime.vocabulary import to_jsonable


def _seed_row(
    instance_id: str,
    *,
    persona_id: str,
    display_name: str,
    mode: str = "chat",
    session_id: str | None = None,
    spawned_by: str | None = None,
    steered_by: list[str] | None = None,
    updated_at=None,
) -> PersonaInstance:
    """Write a store row verbatim — the lane legacy drifted rows arrived by,
    bypassing today's creation-path canonicalization."""
    instance = PersonaInstance(
        id=instance_id,
        persona_id=persona_id,
        role="profile" if persona_id.startswith("profile_") else persona_id,
        display_name=display_name,
        spawned_by=spawned_by,
        steered_by=list(steered_by or []),
        runtime_root=str(roots.store_root()),
        mode=mode,
        default_chat_session_id=session_id,
        updated_at=updated_at or now(),
    )
    path = persona_instance_path(instance_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable(instance), indent=2, sort_keys=True), encoding="utf-8")
    return instance


def _live_row_ids() -> set[str]:
    return {path.stem for path in persona_instances_dir().glob("*.json")}


def test_canonical_persona_instance_id_table():
    # Actor-token drift strips to the instance id.
    assert (
        canonical_persona_instance_id("persona_personainst_neko_supervisor")
        == "personainst_neko_supervisor"
    )
    # Launcher 'persona:<persona_id>' selector tokens resolve to the persona's
    # operator channel when the persona is known.
    assert (
        canonical_persona_instance_id("persona:neko_supervisor", persona_id="neko_supervisor")
        == "personainst_neko_supervisor"
    )
    # Already-canonical and placement ids pass through untouched.
    assert canonical_persona_instance_id("personainst_profile_alice") == "personainst_profile_alice"
    assert canonical_persona_instance_id("personainst_alice_agent_2") == "personainst_alice_agent_2"
    # Unknown persona_ prefixes without the instance marker are not drift.
    assert canonical_persona_instance_id("persona_dev") == "persona_dev"
    assert canonical_persona_instance_id("") is None
    assert canonical_persona_instance_id(None) is None


def test_open_chat_cannot_mint_actor_token_drift_rows():
    store = PersonaInstanceStore()
    instance = bind_chat(store,
        persona_id="neko_supervisor",
        session_id="persona_chat_test_session",
        persona_instance_id="persona:personainst_neko_supervisor_agent_1",
    )
    # A placed instance's id: the agent's bare id is refused, never minted
    # (RT-FU-A-CHAT-OPENED-ON-AN-AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW).
    assert instance.id == "personainst_neko_supervisor_agent_1"
    assert "persona_personainst_neko_supervisor_agent_1" not in _live_row_ids()


def test_identity_alias_helpers_are_pure_over_rows():
    rows = [
        {"persona_instance_id": "personainst_profile_alice", "persona_id": "profile_alice", "mode": "chat"},
        {"persona_instance_id": "persona_personainst_profile_alice", "persona_id": "profile_alice", "mode": "chat"},
        {"persona_instance_id": "personainst_task_x_dev", "persona_id": "dev", "mode": "task_bound"},
    ]
    aliases = identity_aliases_for_rows(rows)
    assert aliases["persona_personainst_profile_alice"] == "personainst_profile_alice"
    assert "personainst_task_x_dev" not in aliases


def test_persona_instance_id_for_matches_canonical_of_selector():
    # The two derivation functions must agree: canonicalizing the launcher's
    # selector for a persona yields exactly persona_instance_id_for.
    for persona_id in ("dev", "backend_dev", "qa", "neko_supervisor", "profile_alice"):
        assert (
            canonical_persona_instance_id(f"persona:{persona_id}", persona_id=persona_id)
            == persona_instance_id_for(persona_id)
        )


# ── Orphan / legacy-role prune ──────────────────────────────────────────────

# --- Phase 4: stale chat-session bindings (the ``session_not_in_db`` class) ----
#
# Live evidence 2026-07-25 (home X:\Eternia\.hermes, profile alice): the
# persona_chat_history projection accounted 10 permanent ``session_not_in_db``
# drops — instances still pointing at chat sessions SessionDB no longer had.
# The projection is READ-ONLY and can only hide those rows, so each orphan was
# one amber unit on Mission Control's parity pill forever. These cover the
# write-path repair.
