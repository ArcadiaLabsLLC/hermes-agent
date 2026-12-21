from __future__ import annotations
from agent_runtime.chats import add_instance, bind_chat

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession, SessionQuery, SessionWindow

from agent_runtime.chats import persona_chat_mint_receipt_path
from agent_runtime.upstream_doors import session_store
import json

import pytest

from agent_runtime.chat_turn import MissionChatTurnPersistOutcome, resolve_mission_chat_turn, mission_chat_turn_record, transition_mission_chat_turn
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import (
    PersonaChatBusyError,
    mint_chat_root,
    PersonaChatRuntimeRegistry,
    current_tool_execution_scope,
    initialize_persona_chat_runtime_registry,
    native_lineage_summary,
    persona_chat_runtime_registry,
    persona_chat_root_lease,
    safe_native_history,
    safe_native_message,
    tool_execution_scope,
)
from agent_runtime.chat_turn.engine.resident_chat_agent import _finish_resident_persona_chat_agent
from tests._downstream.state_db_scope import open_test_store
from agent_runtime.chat_turn.engine.turn_pipeline import chat_history_writes


def _instance(**overrides) -> PersonaInstance:
    values = {
        "id": "personainst_dev_agent_1",
        "persona_id": "dev",
        "role": "dev",
        "display_name": "Dev",
        "profile_id": "dev",
        "runtime_root": "runtime",
    }
    values.update(overrides)
    return PersonaInstance(**values)


def test_03_multiple_roots_repoint_only_the_default(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    first = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="persona_chat_first")
    second = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="persona_chat_second")
    assert first.id == second.id
    assert second.default_chat_session_id == "persona_chat_second"


def test_04_mint_same_key_replays_same_root(isolate_agent_runtime_root, tmp_path):
    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()
    one = mint_chat_root(instance_store=store, session_db=db, persona_id="dev", persona_instance_id="personainst_dev_agent_1", idempotency_key="same")
    two = mint_chat_root(instance_store=store, session_db=db, persona_id="dev", persona_instance_id="personainst_dev_agent_1", idempotency_key="same")
    assert one.session_id == two.session_id


def test_05_mint_different_keys_create_different_roots(isolate_agent_runtime_root, tmp_path):
    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()
    one = mint_chat_root(instance_store=store, session_db=db, persona_id="dev", persona_instance_id="personainst_dev_agent_1", idempotency_key="one", title="Dev chat")
    two = mint_chat_root(instance_store=store, session_db=db, persona_id="dev", persona_instance_id="personainst_dev_agent_1", idempotency_key="two", title="Dev chat")
    assert one.session_id != two.session_id
    titles = session_store(db).sessions
    assert titles.get_title(one.session_id) != titles.get_title(two.session_id)


def _mint_receipt_path(key):
    import hashlib


    return persona_chat_mint_receipt_path(hashlib.sha256(key.encode("utf-8")).hexdigest())


def test_06b_send_and_open_chat_mints_share_one_receipt_store(isolate_agent_runtime_root, tmp_path):
    """RT-CHAT-MINT-TWO-RECEIPT-STORES: one key, one receipt, whichever lane minted it.

    The send lane (dispatch lineage, selected) and open-chat (unselected) used
    to keep separate receipt stores, so the same key answered two roots. Now an
    open-chat replay of a send-minted key resolves the SAME root — and refuses a
    different selection policy as the scope conflict it is."""
    from agent_runtime.chats import PersonaChatMintError

    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()
    sent = mint_chat_root(instance_store=store, session_db=db, persona_id="dev",
                          persona_instance_id="personainst_dev_agent_1", idempotency_key="shared",
                          dispatched_from={"requested_by_session": "persona_chat_sender"})
    receipt = json.loads(_mint_receipt_path("shared").read_text(encoding="utf-8"))
    assert receipt["session_id"] == sent.session_id
    assert receipt["state"] == "bound"
    replay = mint_chat_root(instance_store=store, session_db=db, persona_id="dev",
                            persona_instance_id="personainst_dev_agent_1", idempotency_key="shared")
    assert replay.session_id == sent.session_id
    assert replay.idempotent_replay is True
    assert replay.dispatched_from == {"requested_by_session": "persona_chat_sender"}
    with pytest.raises(PersonaChatMintError) as excinfo:
        mint_chat_root(instance_store=store, session_db=db, persona_id="dev",
                       persona_instance_id="personainst_dev_agent_1", idempotency_key="shared",
                       select=False)
    assert excinfo.value.code == "idempotency_conflict"


def test_06c_a_bound_replay_never_moves_the_pointer_back(isolate_agent_runtime_root, tmp_path):
    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()
    first = mint_chat_root(instance_store=store, session_db=db, persona_id="dev",
                           persona_instance_id="personainst_dev_agent_1", idempotency_key="first")
    second = mint_chat_root(instance_store=store, session_db=db, persona_id="dev",
                            persona_instance_id="personainst_dev_agent_1", idempotency_key="second")
    replay = mint_chat_root(instance_store=store, session_db=db, persona_id="dev",
                            persona_instance_id="personainst_dev_agent_1", idempotency_key="first")
    assert replay.session_id == first.session_id
    assert store.get("personainst_dev_agent_1").default_chat_session_id == second.session_id


def test_07_mint_stamps_exact_owner_metadata(isolate_agent_runtime_root, tmp_path):
    db = open_test_store(tmp_path / "state.db")
    receipt = mint_chat_root(instance_store=PersonaInstanceStore(), session_db=db, persona_id="dev", persona_instance_id="personainst_dev_agent_1", idempotency_key="owner")
    meta = json.loads(session_record_row(db, receipt.session_id)["model_config"])
    assert meta["persona_instance_id"] == "personainst_dev_agent_1"


def test_08_same_root_lease_is_exclusive(isolate_agent_runtime_root):
    with persona_chat_root_lease("root_a"):
        with pytest.raises(PersonaChatBusyError):
            with persona_chat_root_lease("root_a"):
                pass


def test_09_different_root_leases_do_not_contend(isolate_agent_runtime_root):
    with persona_chat_root_lease("root_a"):
        with persona_chat_root_lease("root_b"):
            assert True


def test_09a_a_failed_byte_unlock_is_reported_and_release_still_works(
    isolate_agent_runtime_root, caplog
):
    """A swallowed unlock failure is the producer side of the stale-lock class.

    The release `finally` may never raise and may never skip `os.close(fd)` —
    that part is unchanged and is asserted below by re-acquiring the same root.
    What changed is that the failure is no longer a bare `pass`: without a line
    naming the root, the delivery drain's `lease_busy_ownerless` on the consumer
    side has nothing to correlate against and stays a hypothesis forever.

    THE UNLOCK STUB IS SCOPED (EG-0.1). Dropping it with ``monkeypatch.undo()``
    unwound the shared per-test instance, so the second lease below was taken
    against the OPERATOR's live runtime root — the lease file out there is the
    physical evidence. A scoped context drops the stub and only the stub.
    """

    import logging

    from agent_runtime.chats import persona_chat_continuity

    with pytest.MonkeyPatch.context() as broken_unlock:
        broken_unlock.setattr(
            persona_chat_continuity.lease,
            "unlock_fd",
            lambda fd: (_ for _ in ()).throw(OSError("unlock refused")),
        )

        with caplog.at_level(logging.WARNING, logger=persona_chat_continuity.__name__):
            with persona_chat_root_lease("root_unlock_fail"):
                pass

    warnings = [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING]
    assert any("root_unlock_fail" in message and "unlock" in message.lower() for message in warnings), warnings

    # Behaviour unchanged: the handle close still released the lock, so the
    # very next acquisition of the same root succeeds — with the real `unlock_fd`
    # back, because the context above has exited.
    with persona_chat_root_lease("root_unlock_fail"):
        assert True


def test_10_journal_happy_path_has_six_state_subset(isolate_agent_runtime_root):
    for state in ("pending", "executing", "native_committed", "projected"):
        assert transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state=state) is MissionChatTurnPersistOutcome.PERSISTED
    assert mission_chat_turn_record(session_id="root", client_message_id="client")["state"] == "projected"


def test_11_journal_rejects_backward_transition(isolate_agent_runtime_root):
    transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state="pending")
    transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state="executing")
    assert transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state="pending") is MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION


def test_12_native_committed_can_repair_projection(isolate_agent_runtime_root):
    for state in ("pending", "executing", "native_committed"):
        transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state=state, metadata={"stored_reply": "done"})
    transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state="projected")
    assert mission_chat_turn_record(session_id="root", client_message_id="client")["stored_reply"] == "done"


def test_13_executing_settles_interrupted_keeping_its_facts(isolate_agent_runtime_root, monkeypatch):

    transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state="pending")
    transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state="executing",
                                 metadata={"provider_submitted": True})
    transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state="interrupted")
    record = mission_chat_turn_record(session_id="root", client_message_id="client")
    assert (record["state"], record["provider_submitted"]) == ("interrupted", True)
    monkeypatch.setenv("HERMES_PERSONA_CHAT_FAULT_INJECTION", "after_provider_boundary")
    with pytest.raises(RuntimeError, match="after_provider_boundary"):
        chat_history_writes._persona_chat_fault_injection("after_provider_boundary")


def test_14_exact_interrupted_turn_can_be_dismissed(isolate_agent_runtime_root):
    for state in ("pending", "executing", "interrupted"):
        transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state=state)
    assert resolve_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn") is MissionChatTurnPersistOutcome.PERSISTED


def test_15_dismiss_rejects_turn_mismatch(isolate_agent_runtime_root):
    for state in ("pending", "executing", "interrupted"):
        transition_mission_chat_turn(session_id="root", client_message_id="client", turn_id="turn", state=state)
    assert resolve_mission_chat_turn(session_id="root", client_message_id="client", turn_id="other") is MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION


def test_16_safe_message_redacts_secrets():
    assert "topsecret" not in safe_native_message({"role": "user", "content": "api_key=topsecret"})["content"]


def test_17_safe_message_preserves_admitted_content():
    text = "  preserve indentation\n" * 1400
    assert safe_native_message({"role": "user", "content": text})["content"] == text


def test_18_safe_history_drops_orphan_tool_results():
    assert safe_native_history([{"role": "tool", "tool_call_id": "missing", "content": "x"}]) == []


def test_19_safe_history_preserves_tool_pair_structure():
    rows = safe_native_history([{"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "function": {"name": "read", "arguments": "{}"}}]}, {"role": "tool", "tool_call_id": "call_1", "content": "ok"}])
    assert [row["role"] for row in rows] == ["assistant", "tool"]


def test_safe_history_deduplicates_compression_lineage_turn_copies():
    rows = safe_native_history(
        [
            {"role": "user", "content": "continue", "client_message_id": "turn-1"},
            {"role": "user", "content": "continue", "client_message_id": "turn-1"},
            {
                "role": "assistant",
                "content": "[CONTEXT COMPACTION — REFERENCE ONLY] summary",
                "client_message_id": "turn-1:assistant:0",
            },
            {
                "role": "assistant",
                "content": "done",
                "client_message_id": "turn-1:assistant:2",
            },
            {
                "role": "assistant",
                "content": "done",
                "client_message_id": "turn-1:assistant:4",
            },
        ]
    )

    assert [(row["role"], row["content"]) for row in rows] == [
        ("user", "continue"),
        ("assistant", "[CONTEXT COMPACTION — REFERENCE ONLY] summary"),
        ("assistant", "done"),
    ]


def test_20_registry_reuses_same_root_and_revision():
    registry = PersonaChatRuntimeRegistry()
    one, reused, _, _ = registry.acquire(root_session_id="root", active_session_id="tip", signature="sig", revision="rev", factory=object)
    two, reused_again, _, _ = registry.acquire(root_session_id="root", active_session_id="tip", signature="sig", revision="rev", factory=object)
    assert not reused and reused_again and one.agent is two.agent


def test_21_registry_rebuilds_on_signature_change():
    registry = PersonaChatRuntimeRegistry()
    registry.acquire(root_session_id="root", active_session_id="tip", signature="one", revision="rev", factory=object)
    _, reused, reason, _ = registry.acquire(root_session_id="root", active_session_id="tip", signature="two", revision="rev", factory=object)
    assert not reused and reason == "runtime_signature_changed"


def test_22_registry_rebuilds_on_disk_revision_change():
    registry = PersonaChatRuntimeRegistry()
    registry.acquire(root_session_id="root", active_session_id="tip", signature="sig", revision="one", factory=object)
    _, reused, reason, _ = registry.acquire(root_session_id="root", active_session_id="tip", signature="sig", revision="two", factory=object)
    assert not reused and reason == "disk_revision_changed"


def test_23_registry_lru_is_bounded():
    registry = PersonaChatRuntimeRegistry(max_entries=1)
    registry.acquire(root_session_id="one", active_session_id="one", signature="sig", revision="rev", factory=object)
    registry.acquire(root_session_id="two", active_session_id="two", signature="sig", revision="rev", factory=object)
    assert registry.observation("one", owning_process=True)["runtime_state"] == "cold"


def test_25_tool_scope_is_root_stable_and_restored():
    assert current_tool_execution_scope() is None
    with tool_execution_scope("root"):
        assert current_tool_execution_scope() == "root"
    assert current_tool_execution_scope() is None


def test_26_delete_root_removes_compression_lineage_but_preserves_branch(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    db.sessions.create(NewSession(session_id="root", source="agent_runtime_persona_chat"))
    db.sessions.end("root", "compression")
    db.sessions.create(NewSession(session_id="tip", source="agent_runtime_persona_chat", parent_session_id="root"))
    db.sessions.create(
        NewSession(
            session_id="branch",
            source="agent_runtime_persona_chat",
            parent_session_id="root",
            model_config={"_branched_from": "root"},
        )
    )
    from agent_runtime.chats import delete_compression_lineage

    assert delete_compression_lineage(db, "root") == ["root", "tip"]
    assert session_record_row(db, "branch")["parent_session_id"] is None


def test_26b_delete_root_keeps_reset_and_tool_children_and_follows_inherited_markers(tmp_path):
    """The lineage edge is upstream's non-continuation predicate: a reset fork and a
    ``source='tool'`` child of a compression-ended root survive, while a continuation
    whose inherited marker names ANOTHER row is still lineage, two links deep."""
    db = open_test_store(tmp_path / "state.db")
    db.sessions.create(NewSession(session_id="root", source="agent_runtime_persona_chat"))
    db.sessions.end("root", "compression")
    db.sessions.create(
        NewSession(
            session_id="reset",
            source="agent_runtime_persona_chat",
            parent_session_id="root",
            model_config={"_reset_from": "root"},
        )
    )
    db.sessions.create(NewSession(session_id="tool", source="tool", parent_session_id="root"))
    db.sessions.create(
        NewSession(
            session_id="tip",
            source="agent_runtime_persona_chat",
            parent_session_id="root",
            model_config={"_branched_from": "elsewhere"},
        )
    )
    db.sessions.end("tip", "compression")
    db.sessions.create(
        NewSession(
            session_id="tip2",
            source="agent_runtime_persona_chat",
            parent_session_id="tip",
            model_config={"_branched_from": "elsewhere"},
        )
    )
    from agent_runtime.chats import delete_compression_lineage

    assert delete_compression_lineage(db, "root") == ["root", "tip", "tip2"]
    assert session_record_row(db, "reset")["parent_session_id"] is None
    assert session_record_row(db, "tool")["parent_session_id"] is None


def test_27_json_shaped_tool_secret_is_redacted():
    row = safe_native_message(
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_1",
                    "function": {
                        "name": "terminal",
                        "arguments": '{"token":"topsecret","command":"ok"}',
                    },
                }
            ],
        }
    )
    arguments = row["tool_calls"][0]["function"]["arguments"]
    assert "topsecret" not in arguments
    assert json.loads(arguments) == {"token": "[redacted]", "command": "ok"}


def test_28_safe_history_drops_unpaired_assistant_tool_call():
    rows = safe_native_history(
        [
            {
                "role": "assistant",
                "content": "still useful",
                "tool_calls": [
                    {
                        "id": "call_missing",
                        "function": {"name": "read", "arguments": "{}"},
                    }
                ],
            }
        ]
    )
    assert rows == [{"role": "assistant", "content": "still useful"}]


def test_29_lineage_depth_is_compression_depth_not_turn_count(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    db.sessions.create(NewSession(session_id="root", source="agent_runtime_persona_chat"))
    db.sessions.end("root", "compression")
    db.sessions.create(NewSession(session_id="tip", source="agent_runtime_persona_chat", parent_session_id="root"))
    assert native_lineage_summary(db, "root") == {
        "active_session_id": "tip",
        "continuation_depth": 1,
    }


def test_30_hot_registry_can_be_dark_launched():
    initialize_persona_chat_runtime_registry(enabled=False)
    assert persona_chat_runtime_registry() is None
    initialize_persona_chat_runtime_registry(enabled=True)
    assert persona_chat_runtime_registry() is not None


def test_31_resident_finish_detaches_turn_handles_without_erasing_history():
    marker = object()
    agent = type("Resident", (), {})()
    agent.messages = [{"role": "user", "content": "durable"}]
    agent.status_callback = marker
    agent.tool_progress_callback = marker
    agent.tool_start_callback = marker
    agent.tool_complete_callback = marker
    agent.clarify_callback = marker
    agent._stream_callback = marker
    agent._persona_chat_client_message_id = "client-old"
    agent._persona_chat_turn_id = "turn-old"

    _finish_resident_persona_chat_agent(agent)

    assert agent.messages == [{"role": "user", "content": "durable"}]
    assert agent.status_callback is None
    assert agent.tool_progress_callback is None
    assert agent.tool_start_callback is None
    assert agent.tool_complete_callback is None
    assert agent.clarify_callback is None
    assert agent._stream_callback is None
    assert agent._persona_chat_client_message_id is None
    assert agent._persona_chat_turn_id is None


def test_a_dead_turn_reads_as_interrupted_and_a_live_one_as_in_flight(isolate_agent_runtime_root):
    """RT-SM-AN-ORPHANED-TURN-IS-READ-AS-INTERRUPTED-NOT-REPAIRED-BY-A-BOOT-SWEEP. Live incident 2026-07-25: a
    reaped Launcher killed the serve child mid-turn and the QA record froze at ``executing``. No boot sweep
    writes it now: a session's read shows a record in flight whose root lease is free (a dead executor) as
    ``interrupted``, leaves a lease-held one (a live turn) as it is, and writes nothing.
    Killing mutation (run 2026-12-20): ``markers.dead_turns_read_as_interrupted`` returning ``records`` unchanged ->
    the dead turn reads ``executing``, red."""

    from agent_runtime.chat_turn import mission_chat_turn_records
    from agent_runtime.chats.sessions.persona_chat_history.markers import dead_turns_read_as_interrupted

    def read(root):
        return [r["state"] for r in dead_turns_read_as_interrupted(root, mission_chat_turn_records(session_id=root))]

    for root in ("root_dead", "root_live"):
        transition_mission_chat_turn(
            session_id=root,
            client_message_id="m1",
            turn_id="t1",
            state="pending",
            metadata={"root_chat_session_id": root},
        )
        transition_mission_chat_turn(
            session_id=root,
            client_message_id="m1",
            turn_id="t1",
            state="executing",
        )

    with persona_chat_root_lease("root_live"):
        assert read("root_live") == ["executing"]
    assert read("root_dead") == ["interrupted"]
    # Read, never written: the record is flipped at the chat's next turn.
    assert mission_chat_turn_record(session_id="root_dead", client_message_id="m1")["state"] == "executing"


# ── a mint for a target that can never be served writes nothing ─────────────


def _retired_placement(store: PersonaInstanceStore) -> tuple[PersonaInstance, dict]:
    placement = add_instance(store,
        persona_id="dev", placement_id="dev_agent_2", display_name="Dev (2)"
    )
    return placement, store.retire(placement.id, reason="placement deleted")


def test_mint_refuses_a_retired_target_before_its_first_durable_write(
    isolate_agent_runtime_root, tmp_path
):
    """The litter bug at its source.

    ``mint`` bound the instance LAST — reserve receipt, create session, write
    meta, write title, then ``open_chat``. For a retired placement that final
    bind is a refusal, so the lane always ran to completion first and left a
    titled thread in Mission Control for a dispatch that could never be served.
    The refusal is decidable from the store before any of it, so it is."""

    from agent_runtime.install_roots import roots
    from agent_runtime.agents import RetiredPersonaInstanceError
    from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE

    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()
    placement, archived = _retired_placement(store)

    with pytest.raises(RetiredPersonaInstanceError) as excinfo:
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id=placement.id,
            idempotency_key="dispatch-to-a-retired-placement",
            title="triage the flaky login test",
        )

    assert excinfo.value.code == "retired_persona_instance"
    assert excinfo.value.persona_instance_id == placement.id
    assert str(excinfo.value.archive_path) == archived["archive_path"]
    # Nothing durable survives the refusal: no session row, and not even the
    # receipt directory the reserve step would have created.
    assert [
        entry.as_list_row()
        for entry in db.sessions.list_sessions(
            SessionQuery(sources=(PERSONA_CHAT_SESSION_SOURCE,)), SessionWindow(limit=50, offset=0)
        )
    ] == []
    assert not (roots.store_root() / "persona_chat_mint_receipts").exists()
    # And the tombstone is still a tombstone — the refusal never revives the row.
    assert placement.id not in {row.id for row in store.list_all()}


def test_mint_for_a_live_target_is_untouched_by_the_retirement_precondition(
    isolate_agent_runtime_root, tmp_path
):
    """The precondition must not answer "retired" for a first-ever instance.

    A brand-new instance has no live row either — retirement is that absence
    PLUS a tombstone — so a predicate that keyed on absence alone would refuse
    every first mint in the product."""

    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()
    _retired_placement(store)  # a tombstone exists, for a DIFFERENT id

    receipt = mint_chat_root(
        instance_store=store,
        session_db=db,
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        idempotency_key="first-ever",
        title="Dev chat",
    )

    root = receipt.session_id
    assert receipt.state == "bound"
    assert session_record_row(db, root) is not None
    assert store.get("personainst_dev_agent_1").default_chat_session_id == root


def test_a_flaky_tombstone_probe_cannot_escape_the_mint_lane_untyped(
    isolate_agent_runtime_root, tmp_path, monkeypatch, caplog
):
    """The untyped escape this fix exists to kill, one layer down.

    The precondition's answer comes from filesystem I/O — ``exists`` /
    ``iterdir`` / ``is_file`` over an archive root that in production can be a
    UNC share. This call site handles exactly ONE typed error, so an ``OSError``
    from a flaky root would sail straight past it and reach the operator as the
    traceback the whole fix was about, just with a different exception class.

    The predicate owns the posture so both call sites inherit it: a probe that
    cannot READ the archive cannot PROVE retirement, so it answers "not
    retired" — the pre-flight's existing fail-open — and warns rather than
    failing silently. ``open_chat`` is still the write chokepoint that refuses,
    so the cost of failing open is the litter, never the guarantee.
    """

    import logging

    from agent_runtime.agents import persona_assignments
    from agent_runtime.agents.identity.persona_assignments import retired_ids

    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()

    def _flaky(_instance_id):
        raise OSError("the store root went away mid-probe")

    monkeypatch.setattr(
        retired_ids, "_retired_persona_instance_archive_path", _flaky
    )

    with caplog.at_level(logging.WARNING, logger=persona_assignments.__name__):
        assert store.retired_instance_archive_path("personainst_dev_agent_1") is None
    assert any(
        "retirement tombstone probe failed" in record.getMessage()
        for record in caplog.records
    ), "failing open must not be silent"

    # …and the lane that used to traceback now runs to completion.
    receipt = mint_chat_root(
        instance_store=store,
        session_db=db,
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        idempotency_key="flaky-probe",
        title="Dev chat",
    )

    assert session_record_row(db, receipt.session_id) is not None


def test_a_retire_that_lands_mid_mint_still_leaves_no_titled_thread(
    isolate_agent_runtime_root, tmp_path
):
    """The race the entry precondition could not close, forced open.

    ``retire`` refuses only on a live run/worker binding or an active
    assignment, and a chat mint holds neither until it binds — so a retirement
    landing AFTER the precondition passed used to let the lane reserve, create,
    write meta and TITLE the session before the bind refused, leaving a titled
    thread in Mission Control for a placement that no longer existed. Binding
    before the first session-visible write is what closes it, and this pins the
    ordering rather than the symptom: a bind moved back to the end of the lane
    fails here."""

    from agent_runtime.agents import RetiredPersonaInstanceError
    from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE

    class _RetiringMidLaneStore(PersonaInstanceStore):
        """Retires the target the instant the mint's precondition passes.

        Armed only after setup: ``add_instance`` binds through ``open_chat``,
        which asks this same seam."""

        armed = False

        def assert_bindable(self, **kwargs):
            resolved = super().assert_bindable(**kwargs)
            if self.armed:
                self.armed = False
                super().retire(resolved, reason="placement deleted mid-dispatch")
            return resolved

    db = open_test_store(tmp_path / "state.db")
    store = _RetiringMidLaneStore()
    placement = add_instance(store,
        persona_id="dev", placement_id="dev_agent_2", display_name="Dev (2)"
    )
    store.armed = True

    with pytest.raises(RetiredPersonaInstanceError):
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id=placement.id,
            idempotency_key="retired-while-minting",
            title="triage the flaky login test",
        )

    assert [
        entry.as_list_row()
        for entry in db.sessions.list_sessions(
            SessionQuery(sources=(PERSONA_CHAT_SESSION_SOURCE,)), SessionWindow(limit=50, offset=0)
        )
    ] == []
    assert placement.id not in {row.id for row in PersonaInstanceStore().list_all()}


def test_the_mint_binds_before_it_creates_the_session_row(
    isolate_agent_runtime_root, tmp_path, monkeypatch
):
    # The same ordering, stated positively so the invariant is readable without
    # a fault: nothing a reader would see in Mission Control is written until
    # the target has been proven bindable BY BINDING.
    order: list[str] = []

    from agent_runtime.chats.sessions import persona_chat_root_mint

    real_bind = persona_chat_root_mint.bind_chat

    def _ordered_bind(store, **kwargs):
        order.append("bind")
        return real_bind(store, **kwargs)

    monkeypatch.setattr(persona_chat_root_mint, "bind_chat", _ordered_bind)

    db = open_test_store(tmp_path / "state.db")
    original_create = db.sessions.create

    def create(*args, **kwargs):
        order.append("create_session")
        return original_create(*args, **kwargs)

    db.sessions.create = create
    original_set_title = db.sessions.set_title

    def set_title(*args, **kwargs):
        order.append("title")
        return original_set_title(*args, **kwargs)

    db.sessions.set_title = set_title

    mint_chat_root(
        instance_store=PersonaInstanceStore(),
        session_db=db,
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        idempotency_key="ordering",
        title="Dev chat",
    )

    assert order == ["bind", "create_session", "title"]


def test_the_mint_refusal_names_its_target_the_way_every_other_refusal_does(
    isolate_agent_runtime_root, tmp_path
):
    """One refusal, three enforcement points, ONE spelling of the target id.

    ``mint`` reported the caller's raw token while the dispatch pre-flight and
    ``open_chat`` both report the id the canonical derivation resolved — so a
    caller that spelled the target with a drifted actor token got the same
    refusal under two different names depending on which point happened to
    fire. ``persona_instance_id`` is the field an operator (and the archived
    history it points at) is keyed off; it cannot depend on which guard won.
    """

    from agent_runtime.agents import RetiredPersonaInstanceError

    db = open_test_store(tmp_path / "state.db")
    store = PersonaInstanceStore()
    placement, archived = _retired_placement(store)

    with pytest.raises(RetiredPersonaInstanceError) as excinfo:
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id=f"persona_{placement.id}",
            idempotency_key="drifted-actor-token",
            title="triage the flaky login test",
        )

    assert excinfo.value.persona_instance_id == placement.id
    assert str(excinfo.value.archive_path) == archived["archive_path"]


# ---------------------------------------------------------------------------
# The OTHER end of the early bind: the window it opens, and the retraction that
# closes it. ``open_chat`` runs before ``create_session`` on purpose (above), so
# for the instant between them the instance points at a root no transcript store
# holds — the phantom ``persona_chat_durability`` closed on the CREATE lane by
# persisting at the bind argument. This lane cannot borrow that fix: its
# ``session_db`` is the CALLER's handle and the durability helper acquires the
# process DEFAULT store, so it would write the row into a different database
# from the one this mint's reader dereferences. The bind is retracted instead.
# ---------------------------------------------------------------------------


def test_a_transcript_write_that_fails_retracts_the_bind_it_was_ordered_behind(
    isolate_agent_runtime_root, tmp_path, monkeypatch
):
    """A failed ``create_session`` must leave NO bound phantom pointer.

    Before this, the mint bound first and wrote the row second with nothing in
    between: a ``create_session`` that raised left ``default_chat_session_id``
    naming a root that exists in the instance row and in no SessionDB. That
    pointer never heals — ``resolve_default_chat_session_id_for_instance``
    re-offers a chat-shaped own-instance pointer forever without ever asking
    whether it resolves — so every later ``mission-chat message`` to that agent
    is refused ``unknown_chat_session``.
    """

    import sqlite3

    from agent_runtime.agents import resolve_default_chat_session_id_for_instance
    from agent_runtime.chats import PersonaChatPersistenceError

    bound: list[str] = []
    attempted: list[str] = []

    from agent_runtime.chats.sessions import persona_chat_root_mint

    real_bind = persona_chat_root_mint.bind_chat

    def _recording_bind(store, **kwargs):
        bound.append(kwargs["session_id"])
        return real_bind(store, **kwargs)

    monkeypatch.setattr(persona_chat_root_mint, "bind_chat", _recording_bind)

    db = open_test_store(tmp_path / "state.db")

    def create(*args, **kwargs):
        attempted.append(args[0].session_id)
        raise sqlite3.OperationalError("disk I/O error")

    db.sessions.create = create

    store = PersonaInstanceStore()

    with pytest.raises(PersonaChatPersistenceError) as excinfo:
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id="personainst_dev_agent_1",
            idempotency_key="doomed",
            title="Dev chat",
        )

    # TYPED, and chained — not a raw storage exception escaping into the
    # dispatch lane, which is what an operator would otherwise be handed.
    assert excinfo.value.operation == "session_create"
    assert isinstance(excinfo.value.__cause__, sqlite3.OperationalError)
    # IDENTITY, not mere existence: the row the lane tried to make durable is
    # the very root it bound. A persistence step that "succeeded" for some other
    # id would leave the bound pointer exactly as phantom as no write at all.
    assert len(bound) == 1
    assert attempted == bound

    live = PersonaInstanceStore().get("personainst_dev_agent_1")
    pointer = live.default_chat_session_id
    assert pointer is None, f"the failed mint left a phantom pointer: {pointer!r}"
    # And the read verbs answer the honest "no thread yet", so the next mint
    # makes a fresh, durable root instead of re-offering the dead one.
    assert (
        resolve_default_chat_session_id_for_instance(
            PersonaInstanceStore(), persona_id="dev"
        )
        is None
    )


def test_a_retraction_restores_the_pointer_the_instance_already_had(
    isolate_agent_runtime_root, tmp_path
):
    """Retraction restores; it does not merely clear.

    An instance that already had a working thread must keep it when a LATER
    mint's transcript write fails. Clearing unconditionally would trade a
    phantom for a silently orphaned conversation."""

    from agent_runtime.chats import PersonaChatPersistenceError

    db = open_test_store(tmp_path / "state.db")
    db.fail = False
    original_create = db.sessions.create

    def create(*args, **kwargs):
        if db.fail:
            raise RuntimeError("transcript store went away")
        return original_create(*args, **kwargs)

    db.sessions.create = create

    store = PersonaInstanceStore()

    first = mint_chat_root(
        instance_store=store,
        session_db=db,
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        idempotency_key="first",
        title="Dev chat",
    )
    good_root = first.session_id
    assert store.get("personainst_dev_agent_1").default_chat_session_id == good_root

    db.fail = True
    with pytest.raises(PersonaChatPersistenceError):
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id="personainst_dev_agent_1",
            idempotency_key="second",
            title="Dev chat",
        )

    pointer = PersonaInstanceStore().get("personainst_dev_agent_1").default_chat_session_id
    assert pointer == good_root
    assert session_record_row(db, pointer) is not None, "the restored pointer must resolve"


def test_a_same_key_retry_after_a_failed_mint_still_resolves_the_same_root(
    isolate_agent_runtime_root, tmp_path
):
    """The receipt property has to survive the retraction.

    The retraction undoes the BIND, never the reservation: the receipt is what
    makes the lane idempotent, and a failure that dropped it would let a retry
    mint a SECOND thread for a dispatch that already has one. It is also the
    only cover for the window no in-process rollback can reach — a crash
    between the bind and the row."""

    from agent_runtime.chats import PersonaChatPersistenceError

    db = open_test_store(tmp_path / "state.db")
    db.fail = True
    original_create = db.sessions.create

    def create(*args, **kwargs):
        if db.fail:
            db.fail = False
            raise RuntimeError("transcript store went away")
        return original_create(*args, **kwargs)

    db.sessions.create = create

    store = PersonaInstanceStore()

    with pytest.raises(PersonaChatPersistenceError):
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id="personainst_dev_agent_1",
            idempotency_key="retried",
            title="Dev chat",
        )

    reserved = json.loads(_mint_receipt_path("retried").read_text(encoding="utf-8"))
    assert reserved["state"] == "reserved"

    replay = mint_chat_root(
        instance_store=store,
        session_db=db,
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        idempotency_key="retried",
        title="Dev chat",
    )

    assert replay.session_id == reserved["session_id"]
    assert replay.state == "bound"
    assert session_record_row(db, replay.session_id) is not None
    assert (
        PersonaInstanceStore().get("personainst_dev_agent_1").default_chat_session_id
        == replay.session_id
    )


def test_a_retraction_never_reverts_a_pointer_another_lane_moved(
    isolate_agent_runtime_root, tmp_path
):
    """The retraction is keyed on IDENTITY, not on a pointer being present.

    Between our bind and our failure another lane can legitimately rebind this
    instance. Reverting to the value WE saw before our bind would then erase a
    newer, perfectly durable binding — trading this lane's phantom for someone
    else's. The retraction fires only while the live pointer still names OUR
    root."""

    from agent_runtime.vocabulary import persona_chat_session_id_for
    from agent_runtime.chats import PersonaChatPersistenceError
    from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE

    other_root = persona_chat_session_id_for("personainst_dev_agent_1")

    db = open_test_store(tmp_path / "state.db")
    db.hijack = False
    original_create = db.sessions.create

    def create(*args, **kwargs):
        if not db.hijack:
            return original_create(*args, **kwargs)
        # The concurrent lane lands INSIDE our window and rebinds the
        # instance to a root of its own — durable, written just below.
        bind_chat(PersonaInstanceStore(), persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id=other_root)
        raise RuntimeError("transcript store went away")

    db.sessions.create = create

    store = PersonaInstanceStore()

    mint_chat_root(
        instance_store=store,
        session_db=db,
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        idempotency_key="first",
        title="Dev chat",
    )
    db.sessions.create(
        NewSession(
            session_id=other_root,
            source=PERSONA_CHAT_SESSION_SOURCE,
            model=None,
            system_prompt="Mission Control persona chat for dev",
        )
    )
    db.hijack = True

    with pytest.raises(PersonaChatPersistenceError):
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id="personainst_dev_agent_1",
            idempotency_key="second",
            title="Dev chat",
        )

    pointer = PersonaInstanceStore().get("personainst_dev_agent_1").default_chat_session_id
    assert pointer == other_root, (
        "the retraction reverted a binding it did not make — it must key on the "
        "root it bound, not on whatever pointer happens to be there"
    )
    assert session_record_row(db, pointer) is not None


# ── the half of the bind the retraction used to forget ──────────────────────
#
# ``open_chat`` sets ``instance.mode = "chat"`` in the same breath as it writes
# the pointer. The retraction put the pointers back and left the mode, so a
# retracted FRESH mint produced a row in ``mode == "chat"`` with no chat at all
# — the exact state ``clear_chat_session_binding`` exists to demote away from,
# reached by the one unbind path that does not go through it.
#
# That is not cosmetic. ``persona_instance_summary`` ships ``mode`` on the wire,
# the launcher decodes ``chat`` to ``MissionAgentInstanceMode.chatHistory``
# (``mission_agent_instance.dart``), and its persona-best election ranks
# ``chatHistory`` ABOVE ``configuredIdle``
# (``mission_instance_resolution.dart``'s tier table) — so a retracted mint
# out-ranks a genuinely idle sibling on the strength of a conversation that was
# never written.


def test_a_retracted_fresh_mint_does_not_leave_a_chat_mode_with_no_chat(
    isolate_agent_runtime_root, tmp_path
):
    """The pointers and the mode are ONE fact and move together.

    Asserted through ``persona_instance_summary`` as well as off the row,
    because the wire projection is what the launcher's tier table reads — a fix
    that healed the store field and not the projection would leave the election
    misreading exactly as before.
    """

    import sqlite3

    from agent_runtime.agents import persona_instance_summary
    from agent_runtime.chats import PersonaChatPersistenceError

    db = open_test_store(tmp_path / "state.db")

    def create(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    db.sessions.create = create

    store = PersonaInstanceStore()

    with pytest.raises(PersonaChatPersistenceError):
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id="personainst_dev_agent_1",
            idempotency_key="doomed",
            title="Dev chat",
        )

    live = PersonaInstanceStore().get("personainst_dev_agent_1")
    assert live.default_chat_session_id is None
    assert live.mode == "configured", (
        "the retracted bind left mode='chat' on a row with no chat pointer — "
        "the launcher ranks that row above a genuinely idle sibling when it "
        "elects the instance that represents this persona"
    )
    assert persona_instance_summary(live)["mode"] == "configured"
    assert persona_instance_summary(live)["lifecycle_mode"] == "configured"


def test_a_retracted_rebind_restores_the_mode_it_found_not_a_flat_demotion(
    isolate_agent_runtime_root, tmp_path
):
    """RESTORE, not clear — the mode follows the same rule as the pointer.

    An instance that already had a working thread keeps ``chat`` when a LATER
    mint's transcript write fails, because the pointer it keeps is a real
    conversation. Demoting unconditionally would have traded one inconsistent
    row for another: a live thread whose instance claims to be idle.
    """

    from agent_runtime.chats import PersonaChatPersistenceError

    db = open_test_store(tmp_path / "state.db")
    db.fail = False
    original_create = db.sessions.create

    def create(*args, **kwargs):
        if db.fail:
            raise RuntimeError("transcript store went away")
        return original_create(*args, **kwargs)

    db.sessions.create = create

    store = PersonaInstanceStore()

    first = mint_chat_root(
        instance_store=store,
        session_db=db,
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        idempotency_key="first",
        title="Dev chat",
    )
    good_root = first.session_id
    assert PersonaInstanceStore().get("personainst_dev_agent_1").mode == "chat"

    db.fail = True
    with pytest.raises(PersonaChatPersistenceError):
        mint_chat_root(
            instance_store=store,
            session_db=db,
            persona_id="dev",
            persona_instance_id="personainst_dev_agent_1",
            idempotency_key="second",
            title="Dev chat",
        )

    live = PersonaInstanceStore().get("personainst_dev_agent_1")
    assert live.default_chat_session_id == good_root
    assert live.mode == "chat", (
        "the retraction demoted a row that still owns a live thread; it "
        "restores the pre-bind state, it does not clear"
    )


# -- the rebuild receipt: WHICH component moved ------------------------------
#
# Live defect, 2026-08-23T19:03Z: three consecutive turns of one neko chat each
# recorded ``resident_rebuild_runtime_signature_changed``, and that receipt is
# where the diagnosis stopped -- the composite key can only say that something
# moved. ``acquire`` now diffs the per-component digest map the caller folded
# the key from, so the same rebuild names the component instead.


def _acquire(registry, *, signature, components=None, root="root"):
    return registry.acquire(
        root_session_id=root,
        active_session_id="tip",
        signature=signature,
        revision="rev",
        factory=object,
        signature_components=components,
    )


def test_25_registry_names_the_signature_components_that_moved(caplog):
    """NAMES, never values: the components include prompt- and policy-adjacent
    material (the surface-prompt hash, the resolved tool contract), and the
    diagnostic question is which input moved."""

    import logging

    registry = PersonaChatRuntimeRegistry()
    before = {"persona_revision": "aa", "tool_contract": "bb", "permissions": "cc"}
    after = {"persona_revision": "aa", "tool_contract": "ZZ", "permissions": "YY"}
    _acquire(registry, signature="one", components=before)
    with caplog.at_level(logging.INFO, logger="agent_runtime.chats.sessions.persona_chat_continuity"):
        _, reused, reason, moved = _acquire(registry, signature="two", components=after)

    assert not reused and reason == "runtime_signature_changed"
    assert moved == ("permissions", "tool_contract")
    lines = [
        record.getMessage()
        for record in caplog.records
        if "resident_signature_diff" in record.getMessage()
    ]
    assert lines == ["resident_signature_diff root=root components=permissions,tool_contract"]
    assert "ZZ" not in lines[0] and "YY" not in lines[0]


def test_25b_a_tool_contract_rebuild_names_the_toolsets_that_entered_or_left(caplog):
    """The 61-vs-71 ``tool_contract`` mismatch (2026-10-09) had to be inferred from code:
    the line named the component, not that ``launcher_app_functions`` had entered it.
    Positive control: a rebuild where ``tool_contract`` did NOT move writes no such line."""

    import logging

    registry = PersonaChatRuntimeRegistry()

    def acquire(signature, contract, toolsets):
        return registry.acquire(
            root_session_id="root", active_session_id="tip", signature=signature, revision="rev",
            factory=object, toolsets=toolsets,
            signature_components={"persona_revision": "aa", "tool_contract": contract},
        )

    acquire("one", "bb", ["board", "file", "web"])
    with caplog.at_level(logging.INFO, logger="agent_runtime.chats.sessions.persona_chat_continuity"):
        acquire("two", "ZZ", ["board", "file", "launcher_app_functions"])
        acquire("three", "ZZ", ["board", "file", "launcher_app_functions"])  # control: contract still

    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("resident_tool_contract_diff")]
    assert lines == [
        "resident_tool_contract_diff root=root toolsets_entered=launcher_app_functions toolsets_left=web"
    ]


def test_26_a_component_that_appeared_or_vanished_counts_as_moved():
    """A composition that GAINED or LOST a component is exactly the change this
    receipt exists to surface; treating an absent digest as unchanged would hide
    a whole input arriving or leaving the key."""

    registry = PersonaChatRuntimeRegistry()
    _acquire(registry, signature="one", components={"root": "aa"})
    _, _, _, moved = _acquire(
        registry, signature="two", components={"root": "aa", "workspace_agents": "bb"}
    )
    assert moved == ("workspace_agents",)


def test_27_no_component_map_reports_no_diff_rather_than_a_guess():
    """A caller that supplied no map gets the composite answer and nothing more.
    Fabricating a component list from one side would name inputs nobody
    compared."""

    registry = PersonaChatRuntimeRegistry()
    _acquire(registry, signature="one")
    _, _, reason, moved = _acquire(registry, signature="two", components={"root": "aa"})
    assert reason == "runtime_signature_changed" and moved == ()


def test_28_reuse_and_a_disk_revision_rebuild_report_no_component_diff():
    """The diff belongs to ONE outcome. A reused actor moved nothing, and a
    revision rebuild is the chat's history moving, not its identity."""

    registry = PersonaChatRuntimeRegistry()
    components = {"root": "aa"}
    _acquire(registry, signature="one", components=components)
    _, reused, _, moved = _acquire(registry, signature="one", components=components)
    assert reused and moved == ()

    _, _, reason, moved = registry.acquire(
        root_session_id="root",
        active_session_id="tip",
        signature="one",
        revision="rev-2",
        factory=object,
        signature_components=components,
    )
    assert reason == "disk_revision_changed" and moved == ()


def test_29_the_stored_entry_carries_the_map_its_key_was_folded_from():
    """The map is stored per ENTRY, so the comparison is always against the
    signature that actually built the resident actor -- never against whatever
    the last caller happened to pass."""

    registry = PersonaChatRuntimeRegistry()
    entry, _, _, _ = _acquire(registry, signature="one", components={"root": "aa"})
    assert entry.signature_components == {"root": "aa"}
