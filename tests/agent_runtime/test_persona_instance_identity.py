"""Persona-instance identity: canonical-id chokepoint and chat-binding repair."""

from __future__ import annotations
from agent_runtime.chats import bind_chat

from tests._downstream.state_db_scope import session_record, list_entries

import json
from datetime import datetime, UTC

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from hermes_time import now

from agent_runtime.install_roots import roots
from agent_runtime.agents import persona_instances_dir, persona_instance_path
from agent_runtime.store import EventLog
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


def _event_type(event) -> str:
    if isinstance(event, dict):
        return str(event.get("type") or "")
    return str(getattr(event, "type", "") or "")


def test_persona_instance_id_for_matches_canonical_of_selector():
    # The two derivation functions must agree: canonicalizing the launcher's
    # selector for a persona yields exactly persona_instance_id_for.
    for persona_id in ("dev", "backend_dev", "qa", "neko_supervisor", "profile_alice"):
        assert (
            canonical_persona_instance_id(f"persona:{persona_id}", persona_id=persona_id)
            == persona_instance_id_for(persona_id)
        )


# ── Orphan / legacy-role prune ──────────────────────────────────────────────

_FIXED_NOW = datetime(2026, 7, 12, 20, 0, 0, tzinfo=UTC)
_STALE = datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC)  # ~6 weeks old
_FRESH = datetime(2026, 7, 12, 19, 30, 0, tzinfo=UTC)  # 30 min old


# --- Phase 4: stale chat-session bindings (the ``session_not_in_db`` class) ----
#
# Live evidence 2026-07-25 (home X:\Eternia\.hermes, profile alice): the
# persona_chat_history projection accounted 10 permanent ``session_not_in_db``
# drops — instances still pointing at chat sessions SessionDB no longer had.
# The projection is READ-ONLY and can only hide those rows, so each orphan was
# one amber unit on Mission Control's parity pill forever. These cover the
# write-path repair.


class _FakeSessionDB:
    """Minimal SessionDB stand-in: knows a set of live session ids."""

    def __init__(self, session_ids=(), *, get_raises: bool = False, list_raises: bool = False):
        self.session_ids = list(session_ids)
        self.get_raises = get_raises
        self.list_raises = list_raises

    def list_sessions(self, query, window):
        if self.list_raises:
            raise RuntimeError("session db unreadable")
        limit = window.limit
        return list_entries([{"id": sid} for sid in self.session_ids][:limit])

    @property
    def sessions(self):
        return self

    def get(self, session_id):
        if self.get_raises:
            raise RuntimeError("session db unreadable")
        return session_record({"id": session_id}) if session_id in self.session_ids else None


def _binding_cleared_events() -> list:
    return [
        event
        for event in EventLog().tail(200)
        if _event_type(event) == "persona_instance.chat_binding_cleared"
    ]


def _bind(instance_id: str, *, persona_id: str, session_id: str, mode: str = "chat"):
    instance = _seed_row(
        instance_id,
        persona_id=persona_id,
        display_name=instance_id,
        mode=mode,
        session_id=session_id,
    )
    stored = PersonaInstanceStore().get(instance.id)
    stored.default_chat_session_id = session_id
    PersonaInstanceStore().update(stored)
    return stored


def test_repair_missing_chat_session_bindings_clears_only_the_dangling_pointer():
    from agent_runtime.agents.identity.persona_assignments.repair import repair_missing_chat_session_bindings

    _bind("personainst_gone", persona_id="dev", session_id="persona_chat_gone")
    _bind("personainst_live", persona_id="backend_dev", session_id="persona_chat_live")
    store = PersonaInstanceStore()

    report = repair_missing_chat_session_bindings(
        store,
        session_db=_FakeSessionDB(["persona_chat_live"])
    )

    assert report["applied"] is True
    assert report["repaired_count"] == 1
    assert report["repaired"][0]["persona_instance_id"] == "personainst_gone"
    assert report["repaired"][0]["session_id"] == "persona_chat_gone"
    assert sorted(report["repaired"][0]["cleared_fields"]) == [
        "default_chat_session_id",
    ]

    healed = PersonaInstanceStore().get("personainst_gone")
    assert healed.default_chat_session_id is None
    assert healed.default_chat_session_id is None
    assert healed.mode == "configured"  # demoted once it holds no chat
    untouched = PersonaInstanceStore().get("personainst_live")
    assert untouched.default_chat_session_id == "persona_chat_live"
    assert untouched.mode == "chat"

    # Store mutations always emit an event.
    events = _binding_cleared_events()
    assert len(events) == 1
    payload = events[0].payload if hasattr(events[0], "payload") else events[0]["payload"]
    assert payload["session_id"] == "persona_chat_gone"
    assert payload["reason"] == "session_missing_from_session_db"


def test_repair_missing_chat_session_bindings_dry_run_writes_nothing():
    from agent_runtime.agents.identity.persona_assignments.repair import repair_missing_chat_session_bindings

    _bind("personainst_gone", persona_id="dev", session_id="persona_chat_gone")
    store = PersonaInstanceStore()

    report = repair_missing_chat_session_bindings(
        store,
        apply=False,
        session_db=_FakeSessionDB(["persona_chat_other"]),
    )

    assert report["applied"] is False
    assert report["dry_run"] is True
    assert report["repaired_count"] == 1
    assert report["repaired"][0]["persona_instance_id"] == "personainst_gone"
    # Reported, not repaired: the row and the event log are untouched.
    still_bound = PersonaInstanceStore().get("personainst_gone")
    assert still_bound.default_chat_session_id == "persona_chat_gone"
    assert still_bound.default_chat_session_id == "persona_chat_gone"
    assert still_bound.mode == "chat"
    assert _binding_cleared_events() == []


def test_repair_missing_chat_session_bindings_ignores_blank_legacy_pointers():
    from agent_runtime.agents.identity.persona_assignments.repair import repair_missing_chat_session_bindings

    instance = _bind("personainst_blank", persona_id="dev", session_id="")
    store = PersonaInstanceStore()

    dry = repair_missing_chat_session_bindings(
        store,
        apply=False,
        session_db=_FakeSessionDB(["persona_chat_live"]),
    )
    applied = repair_missing_chat_session_bindings(
        store,
        session_db=_FakeSessionDB(["persona_chat_live"]),
    )

    assert dry["repaired"] == []
    assert dry["repaired_count"] == 0
    assert applied["repaired"] == []
    assert applied["repaired_count"] == 0
    unchanged = store.get(instance.id)
    assert unchanged.default_chat_session_id == ""
    assert unchanged.mode == "chat"
    assert _binding_cleared_events() == []


def test_repair_missing_chat_session_bindings_repairs_a_stored_mission_row():
    """A dangling pointer on a not-yet-archived mission row is stale like any other.
    Kill-mutation: skip mission rows in ``repair_missing_chat_session_bindings``
    → the pointer survives, red."""
    from agent_runtime.agents.identity.persona_assignments.repair import repair_missing_chat_session_bindings

    _bind(
        "personainst_worker",
        persona_id="dev",
        session_id="mission_run_session",
        mode="task_bound",
    )
    report = repair_missing_chat_session_bindings(
        PersonaInstanceStore(),
        session_db=_FakeSessionDB(["persona_chat_other"])
    )

    assert report["repaired_count"] == 1
    assert PersonaInstanceStore().get("personainst_worker").default_chat_session_id is None
    assert len(_binding_cleared_events()) == 1


def test_repair_missing_chat_session_bindings_refuses_on_blind_database():
    from agent_runtime.agents.identity.persona_assignments.repair import repair_missing_chat_session_bindings

    _bind("personainst_gone", persona_id="dev", session_id="persona_chat_gone")
    store = PersonaInstanceStore()

    empty = repair_missing_chat_session_bindings(store, session_db=_FakeSessionDB([]))
    assert empty["skipped"] == "session_db_empty"
    assert empty["repaired_count"] == 0

    unreadable = repair_missing_chat_session_bindings(
        store,
        session_db=_FakeSessionDB([], list_raises=True)
    )
    assert unreadable["skipped"] == "session_db_unavailable"
    assert unreadable["repaired_count"] == 0

    # Enumerates, but every row probe raises: "unknown" is never "absent".
    blind_probe = repair_missing_chat_session_bindings(
        store,
        session_db=_FakeSessionDB(["persona_chat_other"], get_raises=True)
    )
    assert blind_probe["repaired_count"] == 0

    assert PersonaInstanceStore().get("personainst_gone").default_chat_session_id == "persona_chat_gone"
    assert _binding_cleared_events() == []


def test_repair_skips_when_head_home_is_not_authoritative(monkeypatch):
    """The self-resolved SessionDB is only trustworthy under an explicit head
    authority. Without HERMES_HEAD_HOME, a maintenance verb run under a
    profile home probes that profile's (populated!) database and reads every
    operator chat as absent — the live 2026-07-25 reconcile cleared 10 live
    bindings exactly this way. Fail closed with a typed skip instead."""

    from agent_runtime.agents.identity.persona_assignments.repair import repair_missing_chat_session_bindings

    from agent_runtime.chats.sessions import chat_session_db

    _bind("personainst_gone", persona_id="dev", session_id="persona_chat_gone")
    monkeypatch.delenv("HERMES_HEAD_HOME", raising=False)
    monkeypatch.setattr(
        chat_session_db,
        "open_chat_session_db",
        lambda *_args, **_access: (_ for _ in ()).throw(AssertionError("guard must refuse before resolving the DB")),
    )

    report = repair_missing_chat_session_bindings(PersonaInstanceStore())

    assert report["skipped"] == "head_home_not_authoritative"
    assert report["repaired_count"] == 0
    assert PersonaInstanceStore().get("personainst_gone").default_chat_session_id == "persona_chat_gone"
    assert _binding_cleared_events() == []

