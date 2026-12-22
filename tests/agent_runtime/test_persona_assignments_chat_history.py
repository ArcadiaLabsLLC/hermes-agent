"""Persona chat history projection, chat delete and the mission-chat transcript seams.

Split from one 5,169-line file so the per-file runner parallelises it
(FH-PREPUSH-TOUCHED-OVER-BUDGET-PERSONA-ASSIGNMENTS); shared helpers live in
``tests/agent_runtime/persona_assignments_helpers.py``.
"""

from __future__ import annotations
from agent_runtime.chats import add_instance, bind_chat

from tests._downstream.state_db_scope import message_repository, session_record, list_entries

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

from tests._downstream.state_db_scope import session_ids

import json
from types import SimpleNamespace

import pytest

from agent_runtime.agents import persona_instances_archive_dir
from agent_runtime.store import EventLog
from agent_runtime.agents import PersonaInstanceStore, persona_instance_summary
from agent_runtime.chats import persona_chat_history_summary
from hermes_cli.harness_parts.persona import (
    lifecycle_commands,
)
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.persona_assignments_helpers import (
    _assignment_config,
    _FailingTranscriptDB,
    _TranscriptDB,
)
from tests.agent_runtime.persona_samples import save_discovered_profile_persona
from agent_runtime.workspaces import ensure_default_scope

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


class _FakeSessionDB:
    def __init__(self, sessions, messages=None):
        self._session_rows = sessions
        self._message_rows = messages or {}

    def close(self):
        return None

    @property
    def sessions(self):
        return self

    def list_sessions(self, query, window):
        return list_entries(self._session_rows[window.offset:][:window.limit])

    def get(self, session_id):
        return session_record(self._row(session_id))

    def _row(self, session_id):
        for session in self._session_rows:
            if session.get("id") == session_id:
                return dict(session)
        return None

    @property
    def messages(self):
        return message_repository(self._rows_for)

    def _rows_for(self, session_id):
        return list(self._message_rows.get(session_id, []))


def test_persona_chat_history_summary_projects_bound_sessions_redaction_safe(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    instance = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_old_123")

    rows = persona_chat_history_summary(
        persona_instances=[instance],
        session_db=_FakeSessionDB(
            [
                {
                    "id": "chat_old_123",
                    "title": "API_KEY=super-secret",
                    "preview": "Please inspect the proof packet.",
                    "message_count": 7,
                    "input_tokens": 1234,
                    "output_tokens": 56,
                    "cache_read_tokens": 9000,
                    "cache_write_tokens": 300,
                    "started_at": 10,
                    "last_active": 20,
                    "archived": 0,
                },
                {"id": "unbound", "title": "Should not leak"},
            ]
        ),
    )

    assert rows == [
        {
            "session_id": "chat_old_123",
            "persona_id": "dev",
            "persona_instance_id": "personainst_dev_agent_1",
            "title": "Untitled persona chat",
            "last_message_preview": "Please inspect the proof packet.",
            "message_count": 7,
            "visible_message_count": 0,
            "created_at": "1970-01-01T00:00:10.000000Z",
            "updated_at": "1970-01-01T00:00:20.000000Z",
            "state": "open",
            "redaction_status": "redacted",
            "input_tokens": 1234,
            "output_tokens": 56,
            "total_tokens": 1290,
            "cache_read_tokens": 9000,
            "cache_write_tokens": 300,
            "cache_mode": "none",
            "cache_ttl_seconds": None,
            "cache_ttl_basis": None,
            "messages": [],
            "root_chat_session_id": "chat_old_123",
            "active_session_id": "chat_old_123",
            "runtime_state": "unknown",
            "last_runtime_transition": None,
            "runtime_observer_id": "external_cli",
            "runtime_observed_at": None,
            "continuation_depth": 0,
            "last_resumed_at": None,
        }
    ]


def test_persona_chat_history_parity_separates_the_bound_limit_from_lost_sessions(
    isolate_agent_runtime_root,
):
    """The directory's ``limit`` is a bound; ``session_not_in_db`` is a defect.

    Live 2026-07-25 the same envelope carried both (103 + 10) and the Launcher,
    reading only ``dropped``, showed a permanent amber "projection drops 113".
    The classification now travels WITH the envelope.
    """

    from agent_runtime.vocabulary import ProjectionAccountant

    store = PersonaInstanceStore()
    newer = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_new")
    older = bind_chat(store, persona_id="backend_dev", persona_instance_id="personainst_backend_dev_agent_1", session_id="chat_old")
    ghost = bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id="chat_ghost")
    accountant = ProjectionAccountant("persona_chat_history")

    rows = persona_chat_history_summary(
        persona_instances=[newer, older, ghost],
        session_db=_FakeSessionDB(
            [
                {"id": "chat_new", "title": "new", "started_at": 20},
                {"id": "chat_old", "title": "old", "started_at": 10},
            ]
        ),
        limit=1,
        accountant=accountant,
    )

    assert len(rows) == 1
    summary = accountant.summary()
    assert summary["reasons"]["limit"] == 1
    assert summary["reasons"]["session_not_in_db"] == 1
    # Only the deliberate bound is declared by-design; the orphaned binding is
    # a real anomaly an operator can act on (harness persona-instance reconcile).
    assert summary["by_design"] == ["limit"]


def test_persona_chat_history_emits_cache_policy_for_known_provider(isolate_agent_runtime_root):
    # A session whose effective model is an automatic-prefix provider must carry
    # the estimated warm-window policy so the Launcher can render an honest
    # (non-contractual) freshness indicator.
    store = PersonaInstanceStore()
    instance = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_codex_1")

    rows = persona_chat_history_summary(
        persona_instances=[instance],
        session_db=_FakeSessionDB(
            [
                {
                    "id": "chat_codex_1",
                    "title": "codex chat",
                    "message_count": 2,
                    "provider": "openai-codex",
                    "model": "gpt-5.6-luna",
                    "api_mode": "codex",
                    "started_at": 10,
                    "last_active": 20,
                }
            ]
        ),
    )

    assert rows[0]["cache_mode"] == "automatic_prefix"
    assert rows[0]["cache_ttl_basis"] == "estimated"
    assert rows[0]["cache_ttl_seconds"] == 300


def test_persona_chat_history_accounting_ignores_unrelated_session_sources(isolate_agent_runtime_root):
    from agent_runtime.vocabulary import ProjectionAccountant

    store = PersonaInstanceStore()
    instance = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_bound_1")

    accountant = ProjectionAccountant("persona_chat_history")
    rows = persona_chat_history_summary(
        persona_instances=[instance],
        session_db=_FakeSessionDB(
            [
                {"id": "chat_bound_1", "title": "bound", "message_count": 1},
                # Unrelated SessionDB sources (cron/telegram/cli) can never
                # render as persona chat rows: out of scope, NOT drops.
                {"id": "cron_20260618", "source": "cron", "title": "cron run"},
                {"id": "tg_20260620", "source": "telegram", "title": "tg chat"},
                # A genuine persona-chat orphan stays a visible drop.
                {
                    "id": "chat_orphan_1",
                    "source": "agent_runtime_persona_chat",
                    "title": "orphan",
                },
            ]
        ),
        accountant=accountant,
    )

    assert [row["session_id"] for row in rows] == ["chat_bound_1"]
    summary = accountant.summary()
    assert summary["considered"] == 2
    assert summary["included"] == 1
    assert summary["dropped"] == 1
    assert summary["reasons"] == {"no_instance_match": 1}


def _retired_and_lost_sessions(store):
    """(live, retiring, the retired holder's session rows): one live chat, one whose holder the
    operator retired through the first-class verb, one bound to an id that exists NOWHERE."""

    live = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_live_1")
    retiring = add_instance(store,
        persona_id="qa",
        placement_id="scene_child_9_agent_2",
        display_name="QA (9)",
    )
    retired_session_id = retiring.default_chat_session_id
    assert retired_session_id
    store.retire(retiring.id, reason="placement deleted")
    sessions = [
        {"id": "chat_live_1", "title": "live", "message_count": 1},
        {
            "id": retired_session_id,
            "source": "agent_runtime_persona_chat",
            "title": "retired placement chat",
            "model_config": {"persona_instance_id": retiring.id},
        },
        {
            "id": "chat_lost_1",
            "source": "agent_runtime_persona_chat",
            "title": "lost binding",
            "model_config": {"persona_instance_id": "personainst_never_placed_c30e16a4"},
        },
    ]
    return live, retiring, sessions


def test_persona_chat_history_keeps_a_retired_holders_chat_and_drops_a_lost_binding(
    isolate_agent_runtime_root,
):
    # HC-H2 told a retired holder's chat apart from a lost binding by dropping the first by design.
    # RT-AN-AGENTS-SAVED-CHATS-STAY-IN-CHAT-HISTORY-AFTER-THE-COPY-THAT-HELD-THEM-IS-RETIRED (owner
    # RULED 2026-11-21: "chat history is still a thing"): the retired holder's chat now LISTS, under
    # its agent and flagged ``holder_retired``; the lost binding is still the one anomaly.
    from agent_runtime.vocabulary import ProjectionAccountant

    store = PersonaInstanceStore()
    live, retiring, sessions = _retired_and_lost_sessions(store)
    accountant = ProjectionAccountant("persona_chat_history")
    rows = persona_chat_history_summary(
        persona_instances=[live], session_db=_FakeSessionDB(sessions), accountant=accountant,
    )

    by_session = {row["session_id"]: row for row in rows}
    assert set(by_session) == {"chat_live_1", retiring.default_chat_session_id}
    kept = by_session[retiring.default_chat_session_id]
    assert (kept["persona_id"], kept["persona_instance_id"], kept["holder_retired"]) == ("qa", retiring.id, True)
    assert "holder_retired" not in by_session["chat_live_1"]
    summary = accountant.summary()
    assert (summary["considered"], summary["included"], summary["dropped"]) == (3, 2, 1)
    assert summary["reasons"] == {"no_instance_match": 1}


def test_a_retired_holder_whose_archive_cannot_be_read_is_still_dropped_by_design(
    isolate_agent_runtime_root, monkeypatch,
):
    """HC-H2's split survives for the one case the history cannot list: the holder is retired but its
    archive row will not read. Still ``instance_retired``, by design, never ``no_instance_match``."""
    from agent_runtime.agents.identity.persona_assignments import retired_ids as retire_module
    from agent_runtime.vocabulary import ProjectionAccountant

    store = PersonaInstanceStore()
    live, retiring, sessions = _retired_and_lost_sessions(store)
    monkeypatch.setattr(retire_module, "retired_instance_row", lambda store, instance_id: None)
    accountant = ProjectionAccountant("persona_chat_history")
    rows = persona_chat_history_summary(
        persona_instances=[live], session_db=_FakeSessionDB(sessions), accountant=accountant,
    )

    assert [row["session_id"] for row in rows] == ["chat_live_1"]
    summary = accountant.summary()
    assert summary["reasons"] == {"instance_retired": 1, "no_instance_match": 1}
    assert summary["by_design"] == ["instance_retired"]
    samples = {sample["entity_id"]: sample for sample in accountant.drop_samples()}
    assert samples[retiring.default_chat_session_id]["code"] == "instance_retired"
    assert samples[retiring.default_chat_session_id]["detail"] == retiring.id
    assert samples["chat_lost_1"]["code"] == "no_instance_match"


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


def test_persona_chat_history_summary_empty_bound_chat_is_safe_placeholder(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    instance = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="chat_empty_123")

    rows = persona_chat_history_summary(
        persona_instances=[instance],
        session_db=_FakeSessionDB(
            [
                {
                    "id": "chat_empty_123",
                    "source": "agent_runtime_persona_chat",
                    "system_prompt": "Mission Control persona chat for dev",
                    "title": None,
                    "preview": None,
                    "message_count": 0,
                    "started_at": 100,
                    "last_active": 100,
                    "archived": 0,
                }
            ]
        ),
    )

    assert rows[0]["session_id"] == "chat_empty_123"
    assert rows[0]["last_message_preview"] == "No messages yet."
    assert rows[0]["message_count"] == 0
    assert rows[0]["redaction_status"] == "safe"


def test_persona_chat_history_hides_bound_session_deleted_from_session_db(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    instance = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="deleted_chat_123")

    rows = persona_chat_history_summary(
        persona_instances=[instance],
        session_db=_FakeSessionDB([]),
    )

    assert rows == []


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


def test_persona_chat_history_summary_ignores_task_bound_worker_sessions(isolate_agent_runtime_root):
    from agent_runtime.vocabulary import PersonaInstance

    task_bound = PersonaInstance(
        id="personainst_dev_agent_1",
        persona_id="dev",
        role="dev",
        display_name="Launcher Dev Agent",
        runtime_root="runtime",
        mode="task_bound",
    )

    rows = persona_chat_history_summary(
        persona_instances=[task_bound],
        session_db=_FakeSessionDB(
            [
                {
                    "id": "worker_session_123",
                    "title": None,
                    "preview": "# Agent Runtime Tick Context ## Task",
                    "message_count": 2,
                    "started_at": 10,
                    "last_active": 20,
                }
            ]
        ),
    )

    assert rows == []


def test_persona_chat_history_summary_projects_builtin_chat_source_when_worker_overwrites_binding(
    isolate_agent_runtime_root,
):
    from agent_runtime.vocabulary import PersonaInstance

    task_bound = PersonaInstance(
        id="personainst_qa_agent_1",
        persona_id="qa",
        role="qa",
        display_name="QA Agent",
        runtime_root="runtime",
        mode="task_bound",
    )

    rows = persona_chat_history_summary(
        persona_instances=[task_bound],
        session_db=_FakeSessionDB(
            [
                {
                    "id": "chat_qa_123",
                    "source": "agent_runtime_persona_chat",
                    "system_prompt": "Mission Control persona chat for qa",
                    "title": None,
                    "preview": "hi, what's your take on shipping fast?",
                    "message_count": 2,
                    "started_at": 100,
                    "last_active": 200,
                    "archived": 0,
                }
            ],
            messages={
                "chat_qa_123": [
                    {
                        "id": "msg_1",
                        "role": "user",
                        "content": "hi, what's your take on shipping fast?",
                    }
                ]
            },
        ),
    )

    assert rows[0]["session_id"] == "chat_qa_123"
    assert rows[0]["persona_id"] == "qa"
    assert rows[0]["persona_instance_id"] == "personainst_qa_agent_1"
    assert rows[0]["title"] == "hi, what's your take on shipping fast?"
    assert rows[0]["messages"][0]["text"] == "hi, what's your take on shipping fast?"


def _mission_chat_test_args(client_message_id: str, *, stream: bool = False):
    return SimpleNamespace(
        persona_id="dev",
        persona_instance_id="personainst_dev_agent_1",
        session_id="persona_chat_personainst_dev_agent_1",
        task_id=None,
        goal_id=None,
        message="please answer",
        surface_prompt="",
        intent_hint="chat",
        requested_by="test",
        client_message_id=client_message_id,
        stream=stream,
        max_seconds=5.0,
        json=True,
    )


def test_mission_chat_never_forwards_retired_goal_opt_in(
    monkeypatch,
    capsys,
    isolate_agent_runtime_root,
):
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_anchor, chat_turn_message, chat_turn_root
    from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
    from tests.chat_turn_request import unserved_turn

    db = _TranscriptDB()
    seen = []

    class _ProviderSpy:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, persona, message, **kwargs):
            seen.append("allow_mission_goal" in kwargs)
            return SimpleNamespace(
                final_response="provider reply",
                input_tokens=1,
                output_tokens=2,
                total_tokens=3,
                raw={},
            )

    monkeypatch.setattr(chat_turn_anchor, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(chat_turn_root, "_default_persona_session_db", lambda: db)
    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _ProviderSpy)

    normal = _mission_chat_test_args("client_chat_only")
    assert chat_turn_message._cmd_mission_chat_message(unserved_turn(normal)) == 0
    capsys.readouterr()

    assert seen == [False]


@pytest.mark.parametrize("operation", ["session_create"])
def test_mission_chat_required_pre_model_transcript_failure_skips_provider(
    operation,
    monkeypatch,
    capsys,
    isolate_agent_runtime_root,
):
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_anchor, chat_turn_message, chat_turn_root
    from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
    from tests.chat_turn_request import unserved_turn

    provider_calls = []

    class _ProviderSpy:
        def __init__(self, *args, **kwargs):
            provider_calls.append("constructed")

        def mission_chat_reply(self, *args, **kwargs):
            provider_calls.append("called")
            raise AssertionError("provider must not run after transcript persistence failure")

    monkeypatch.setattr(chat_turn_anchor, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(
        chat_turn_root,
        "_default_persona_session_db",
        lambda: _FailingTranscriptDB(operation),
    )
    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _ProviderSpy)

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_mission_chat_test_args(f"client_pre_model_{operation}"))
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["execution_state"] == "failed"
    assert payload["persistence_operation"] == operation
    assert provider_calls == []


def test_mission_chat_session_db_acquisition_failure_is_typed_and_skips_provider(
    monkeypatch,
    capsys,
    isolate_agent_runtime_root,
):
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_anchor, chat_turn_message
    from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
    from tests.chat_turn_request import unserved_turn

    provider_calls = []

    def _fail_session_db(*args, **kwargs):
        raise OSError("simulated canonical DB open failure")

    class _ProviderSpy:
        def __init__(self, *args, **kwargs):
            provider_calls.append("constructed")

    monkeypatch.setattr(chat_turn_anchor, "load_agent_runtime_config", _assignment_config)
    # The turn's writer lease opens its own SessionDB on the profile's shared store (chat_session_writer).
    import persistence_assembly
    monkeypatch.setattr(persistence_assembly, "open_persistence", _fail_session_db)
    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _ProviderSpy)

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_mission_chat_test_args("client_db_acquire_failure", stream=True))
    )

    assert code == 2
    frames = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(frames) == 1
    assert frames[0]["type"] == "chat.final"
    assert frames[0]["ok"] is False
    assert frames[0]["persistence_operation"] == "session_db_acquire"
    assert provider_calls == []


def test_mission_chat_fake_runtime_does_not_use_legacy_assistant_append(
    monkeypatch,
    capsys,
    isolate_agent_runtime_root,
):
    from agent_runtime.chat_turn import mission_chat_turn_record
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_anchor, chat_turn_message, chat_turn_root
    from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
    from tests.chat_turn_request import unserved_turn

    db = _FailingTranscriptDB("assistant_append")
    provider_calls = []

    class _ProviderSpy:
        def __init__(self, *args, **kwargs):
            provider_calls.append("constructed")

        def mission_chat_reply(self, persona, message, **kwargs):
            provider_calls.append("called")
            kwargs["stream_callback"]("provider reply")
            return SimpleNamespace(
                final_response="provider reply",
                input_tokens=1,
                output_tokens=2,
                total_tokens=3,
                raw={},
            )

    monkeypatch.setattr(chat_turn_anchor, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(chat_turn_root, "_default_persona_session_db", lambda: db)
    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _ProviderSpy)

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_mission_chat_test_args("client_assistant_db_failure", stream=True))
    )

    assert code == 0
    frames = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert provider_calls == ["constructed", "called"]
    assert frames[-1]["type"] == "chat.final"
    assert frames[-1]["ok"] is True
    terminal_frames = [frame for frame in frames if frame.get("type") == "turn.end"]
    assert terminal_frames
    assert {frame.get("state") for frame in terminal_frames} == {"completed"}
    record = mission_chat_turn_record(
        session_id="persona_chat_personainst_dev_agent_1",
        client_message_id="client_assistant_db_failure",
    )
    assert record["state"] == "projected"


def test_persona_instance_create_persists_empty_operator_chat_history(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    cfg = _assignment_config()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    save_discovered_profile_persona("reviewer", make_profile=True)
    ensure_default_scope(boot=True)  # the chat opens on an instance placed in the Default workspace

    def _args(display_name: str):
        return SimpleNamespace(
            persona_id="profile_reviewer",
            display_name=display_name,
            title=f"{display_name} chat",
            message="New operator chat opened. Wait for operator input.",
            requested_by="test",
            json=True,
            client_message_id=None,
            session_id=None,
            add_instance=False,
            placement_id=None,
        )

    def _create(display_name: str) -> tuple[str, str]:
        assert lifecycle_commands._cmd_persona_instance_create(_args(display_name)) == 0
        instance_id = json.loads(capsys.readouterr().out)["persona_instance_id"]
        return instance_id, PersonaInstanceStore().get(instance_id).default_chat_session_id

    instance_id, first_session_id = _create("Reviewer One")
    _, second_session_id = _create("Reviewer Two")

    assert first_session_id != second_session_id
    db = chat_store()
    placed_with, = set(session_ids(db)) - {first_session_id, second_session_id}  # the chat its placement made
    assert placed_with.startswith(f"persona_chat_{instance_id}_") and len(session_ids(db)) == 3

    rows = persona_chat_history_summary(
        persona_instances=PersonaInstanceStore().list_all(),
        session_db=db,
    )
    by_session = {row["session_id"]: row for row in rows}

    assert set(by_session) == {placed_with, first_session_id, second_session_id}
    assert by_session[first_session_id]["persona_id"] == "profile_reviewer"
    assert by_session[first_session_id]["persona_instance_id"] == instance_id
    assert by_session[first_session_id]["last_message_preview"] == "No messages yet."
    assert by_session[first_session_id]["redaction_status"] == "safe"
    assert by_session[second_session_id]["last_message_preview"] == "No messages yet."
    assert by_session[second_session_id]["redaction_status"] == "safe"


def test_persona_chat_delete_removes_session_and_clears_binding(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    from agent_runtime.chat_verbs import chat_delete
    from agent_runtime.chats import create_operator_chat
    from agent_runtime.chats.sessions import open_chat
    from hermes_cli.harness_parts.persona import chat_commands

    cfg = _assignment_config()
    db = _TranscriptDB()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(chat_delete, "default_persona_session_db", lambda: db)
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: db)

    store = PersonaInstanceStore()
    instance = create_operator_chat(
        store,
        persona_id="profile_reviewer",
        display_name="Reviewer",
    )
    db.sessions.create(
        NewSession(session_id=instance.default_chat_session_id, source="agent_runtime_persona_chat")
    )
    db.messages.append(instance.default_chat_session_id, NewMessage(role="user", content="delete this"))

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id=instance.default_chat_session_id,
            persona_id=instance.persona_id,
            persona_instance_id=instance.id,
            requested_by="test",
            json=True,
        )
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["deleted_session"] is True
    assert payload["cleared_bindings"] == [instance.id]
    assert instance.default_chat_session_id not in session_ids(db)
    updated = PersonaInstanceStore().get(instance.id)
    assert updated.default_chat_session_id is None
    assert updated.mode == "configured"
    assert persona_chat_history_summary(persona_instances=[updated], session_db=db) == []


def test_persona_chat_delete_clears_stale_binding_when_session_already_missing(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    from agent_runtime.chat_verbs import chat_delete
    from agent_runtime.chats.sessions import open_chat
    from hermes_cli.harness_parts.persona import chat_commands

    cfg = _assignment_config()
    db = _TranscriptDB()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(chat_delete, "default_persona_session_db", lambda: db)
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: db)

    store = PersonaInstanceStore()
    instance = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="deleted_chat_123")

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id="deleted_chat_123",
            persona_id="dev",
            persona_instance_id=instance.id,
            requested_by="test",
            json=True,
        )
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["deleted_session"] is False
    assert payload["cleared_bindings"] == [instance.id]
    assert PersonaInstanceStore().get(instance.id).default_chat_session_id is None


def test_persona_chat_delete_unbinds_every_row_pointing_at_the_deleted_session(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """Delete is the moment the pointer becomes dangling — clear ALL of them.

    A drifted/sibling row holding the same session id used to survive the
    owner-filtered loop, and the projection could then only hide it and account
    a permanent ``session_not_in_db`` parity drop (live 2026-07-25: 10 of them).
    """

    from agent_runtime.chat_verbs import chat_delete
    from agent_runtime.chats import create_operator_chat
    from agent_runtime.chats.sessions import open_chat
    from hermes_cli.harness_parts.persona import chat_commands

    cfg = _assignment_config()
    db = _TranscriptDB()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(chat_delete, "default_persona_session_db", lambda: db)
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: db)

    store = PersonaInstanceStore()
    owner = create_operator_chat(store, persona_id="profile_reviewer", display_name="Reviewer")
    db.sessions.create(NewSession(session_id=owner.default_chat_session_id, source="agent_runtime_persona_chat"))

    sibling = bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id="persona_chat_sibling_seed")
    sibling.default_chat_session_id = owner.default_chat_session_id
    store.update(sibling)

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id=owner.default_chat_session_id,
            persona_id=owner.persona_id,
            persona_instance_id=owner.id,
            requested_by="test",
            json=True,
        )
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert sorted(payload["cleared_bindings"]) == sorted([owner.id, sibling.id])
    healed = PersonaInstanceStore()
    assert healed.get(owner.id).default_chat_session_id is None
    assert healed.get(sibling.id).default_chat_session_id is None
    # Store mutations always emit an event.
    cleared = [
        event
        for event in EventLog().tail(200)
        if getattr(event, "type", None) == "persona_instance.chat_binding_cleared"
    ]
    assert {event.payload["persona_instance_id"] for event in cleared} == {owner.id, sibling.id}
    assert {event.payload["reason"] for event in cleared} == {"chat_deleted"}


def test_persona_chat_delete_reports_missing_without_silent_success(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    from agent_runtime.chat_verbs import chat_delete
    from agent_runtime.chats.sessions import open_chat
    from hermes_cli.harness_parts.persona import chat_commands

    cfg = _assignment_config()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(chat_delete, "default_persona_session_db", lambda: _TranscriptDB())
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: _TranscriptDB())

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id="missing_chat_123",
            persona_id="dev",
            persona_instance_id="personainst_dev_agent_1",
            requested_by="test",
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["status"] == "not_found"
    assert payload["error"] == "persona chat session not found: missing_chat_123"


def test_persona_chat_delete_rejects_foreign_instance_before_mutation(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    from agent_runtime.chat_verbs import chat_delete
    from agent_runtime.chats import create_operator_chat
    from agent_runtime.chats.sessions import open_chat
    from hermes_cli.harness_parts.persona import chat_commands

    cfg = _assignment_config()
    db = _TranscriptDB()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(chat_delete, "default_persona_session_db", lambda: db)
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: db)

    store = PersonaInstanceStore()
    owner = create_operator_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", display_name="Owner")
    foreign = add_instance(store,
        persona_id="qa", placement_id="foreign-delete_agent_2", display_name="Foreign"
    )
    db.sessions.create(NewSession(session_id=owner.default_chat_session_id, source="agent_runtime_persona_chat"))
    db.messages.append(owner.default_chat_session_id, NewMessage(role="user", content="must survive"))

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id=owner.default_chat_session_id,
            persona_id=foreign.persona_id,
            persona_instance_id=foreign.id,
            requested_by="test",
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error_kind"] == "foreign_chat_session"
    assert session_record_row(db, owner.default_chat_session_id) is not None
    assert PersonaInstanceStore().get(owner.id).default_chat_session_id == owner.default_chat_session_id

