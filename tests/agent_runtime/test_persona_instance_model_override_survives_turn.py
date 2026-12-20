"""An instance model override survives a turn that loaded the row before it.

Live 2026-10-01 (``personainst_dev_agent_8b319ebf``): set-model gpt-6-luna at
19:43:01Z, inside a turn admitted at 19:40:41Z. The turn's settle wrote its
admission-time copy of the row back at 19:54:36Z, the override was gone, and
nothing in the event log said so.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.vocabulary import WorkerSessionState
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit.settle import _SettlePhases
from agent_runtime.agents.identity.persona_assignments.chat_binding import create_operator_chat

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def _chat_instance(store: PersonaInstanceStore):
    return create_operator_chat(
        store,
        persona_id="profile:alice", display_name="Alice Agent", session_id="chat_alice"
    )


def test_turn_settle_does_not_revert_a_model_pick_made_mid_turn(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    instance = _chat_instance(store)
    admitted_copy = store.get(instance.id)  # the turn's admission-time row

    store.update_profile(instance.id, provider="openai-codex", model="gpt-6-luna", requested_by="launcher")
    store.update_profile(instance.id, display_name="Renamed Mid-Turn")

    turn = SimpleNamespace(
        instance=admitted_copy,
        session_id="chat_alice",
        instance_store=store,
        warnings=[],
    )
    turn._warn = lambda kind, detail, step=None: turn.warnings.append((kind, detail, step))
    _SettlePhases._return_instance_to_idle(turn)

    after = store.get(instance.id)
    assert turn.warnings == []
    assert after.state == WorkerSessionState.IDLE
    assert after.default_chat_session_id == "chat_alice"
    assert (after.provider, after.model) == ("openai-codex", "gpt-6-luna")
    # Not a model-tier field, so only the settle's field-scoped write protects it.
    assert after.display_name == "Renamed Mid-Turn"


T1 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
T2 = datetime(2026, 12, 20, 13, 0, tzinfo=UTC)


def _write_through_update(store, held, name):
    held.display_name = name
    store.update(held)


def _write_through_update_profile(store, held, name):
    # ``update_profile`` read its row before the newer lane landed (it reads outside the record lock).
    real_get, reads = store.get, iter([held])
    store.get = lambda instance_id: next(reads, None) or real_get(instance_id)
    store.update_profile(held.id, display_name=name)


@pytest.mark.parametrize("lane, field, clock", [
    ("model", "model", "model_override_issued_at"),
    ("slots", "primary_slot", "slots_issued_at"),
])
@pytest.mark.parametrize("writer", [_write_through_update, _write_through_update_profile])
@pytest.mark.parametrize("copy_clock, stored_wins", [(None, True), (T1, True), (T2, False)],
                         ids=["missing-clock", "older-clock", "equal-clock-copy-wins"])
def test_a_stale_held_copy_never_undoes_a_newer_lane(
    isolate_agent_runtime_root, lane, field, clock, writer, copy_clock, stored_wins
):
    store = PersonaInstanceStore()
    instance = _chat_instance(store)
    held = store.get(instance.id)  # a writer holds the row …
    store.patch_fields(instance.id, **{field: "newer", clock: T2})  # … a newer lane lands …
    setattr(held, field, "held")
    setattr(held, clock, copy_clock)
    writer(store, held, "Written By The Holder")  # … and the holder writes its copy back.

    after = store.get(instance.id)
    assert after.display_name == "Written By The Holder"
    assert (getattr(after, field), getattr(after, clock)) == (("newer", T2) if stored_wins else ("held", T2))


def test_patch_fields_writes_only_the_named_fields_onto_a_fresh_read(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    instance = _chat_instance(store)
    store.update_profile(instance.id, display_name="Alice Lead", skills=["local/technical-writing"])

    written = store.patch_fields(instance.id, skill_manifest_hash="abc123")

    assert written.skill_manifest_hash == "abc123"
    assert written.display_name == "Alice Lead"
    assert written.skill_overrides == ["local/technical-writing"]
    with pytest.raises(AttributeError):
        store.patch_fields(instance.id, not_a_field=1)
