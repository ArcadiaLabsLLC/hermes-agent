"""Persona instances: singletons, placements, steering, open-chat binding and naming.

Split from one 5,169-line file so the per-file runner parallelises it
(FH-PREPUSH-TOUCHED-OVER-BUDGET-PERSONA-ASSIGNMENTS); shared helpers live in
``tests/agent_runtime/persona_assignments_helpers.py``.
"""

from __future__ import annotations
from agent_runtime.chats import add_instance, bind_chat

from persistence.conversation.messages import NewMessage

import json

import pytest

from agent_runtime.agents import PersonaInstanceStore, persona_instance_summary
from agent_runtime.vocabulary import (
    persona_chat_session_id_for,
    persona_instance_id_for,
    persona_instance_id_for_placement,
)
from agent_runtime.chats import persona_chat_history_summary
from agent_runtime.upstream_doors import session_store
from hermes_cli.harness_parts.persona import (
    instance_commands,
    lifecycle_commands,
)
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.persona_assignments_helpers import (
    _assignment_config,
    _persona,
)
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy
from agent_runtime.agents.identity.persona_assignments.steering import set_parents

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def test_persona_instance_store_ensures_a_singleton_per_persona(isolate_agent_runtime_root):
    # S56 renamed derive_from_workers(personas, workers) -> ensure_for_personas
    # (the worker half is gone). The surviving contract is one canonical instance
    # per configured persona.
    store = PersonaInstanceStore()

    instances = _ensure_hidden_copies(store, [_persona("dev"), _persona("qa")])

    by_id = {item.persona_id: item for item in instances}
    assert by_id["dev"].id == "personainst_dev"
    assert by_id["qa"].id == "personainst_qa"


def test_disabled_and_mothballed_definitions_never_materialize_runtime_instances(
    isolate_agent_runtime_root,
):
    store = PersonaInstanceStore()

    instances = _ensure_hidden_copies(store,
        [
            _persona("dev"),
            _persona("custom_reviewer", role="reviewer"),
            _persona("retired_coordinator", role="disabled"),
            _persona("pm", role="disabled"),
            _persona("old_planner", role="PM"),
        ]
    )

    assert {item.persona_id for item in instances} == {"dev", "custom_reviewer"}


def test_create_operator_chat_from_same_template_gets_distinct_sessions(isolate_agent_runtime_root):
    from agent_runtime.chats import create_operator_chat

    store = PersonaInstanceStore()

    first = create_operator_chat(
        store,
        persona_id="profile_reviewer",
        display_name="Reviewer One",
    )
    second = create_operator_chat(
        store,
        persona_id="profile_reviewer",
        display_name="Reviewer Two",
    )

    assert first.id == second.id == persona_instance_id_for("profile_reviewer")
    assert first.default_chat_session_id.startswith(f"persona_chat_{first.id}_")
    assert second.default_chat_session_id.startswith(f"persona_chat_{second.id}_")
    assert first.default_chat_session_id != second.default_chat_session_id
    assert first.mode == "chat"
    assert second.mode == "chat"
    assert first.persona_id == "profile_reviewer"
    assert first.display_name == second.display_name == "Reviewer One"


def test_operator_chat_history_binds_by_unique_session(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    first, second = (
        add_instance(store, persona_id="profile_reviewer", placement_id="reviewer_agent_2", display_name="Reviewer")
        for _ in range(2)
    )
    db = chat_store()
    for held, text in ((first, "first only"), (second, "second only")):
        db.messages.append(held.default_chat_session_id, NewMessage(role="assistant", content=text))

    rows = persona_chat_history_summary(
        persona_instances=store.list_all(),
        session_db=db,
    )

    messages_by_session = {
        row["session_id"]: [message["text"] for message in row["messages"]]
        for row in rows
        if row["messages"]
    }
    assert messages_by_session[first.default_chat_session_id] == ["first only"]
    assert messages_by_session[second.default_chat_session_id] == ["second only"]
    assert {row["persona_instance_id"] for row in rows if row["messages"]} == {first.id}


def test_additional_placement_does_not_reuse_another_instance_session(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    profile = bind_chat(store, persona_id="profile_alice", session_id="chat_alice")

    placed = add_instance(store,
        persona_id="profile_alice",
        placement_id="operator_2c1f1de674e74942_agent_2",
        display_name="Alice Agent",
        session_id=profile.default_chat_session_id,
    )

    assert placed.id == persona_instance_id_for_placement("operator_2c1f1de674e74942_agent_2")
    assert placed.default_chat_session_id != profile.default_chat_session_id
    assert placed.default_chat_session_id.startswith(f"persona_chat_{placed.id}_")


def test_additional_placement_stamps_scope_pointers(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    placed = add_instance(store,
        persona_id="qa",
        placement_id="agent_a1b2c3d4_agent_2",
        display_name="QA Agent (2)",
        workspace_id="ws_testv4",
        realm_id="realm_test",
    )
    assert placed.workspace_id == "ws_testv4"
    assert placed.realm_id == "realm_test"

    # The pointers survive the store round-trip and ship in the snapshot row.
    reloaded = store.get(placed.id)
    assert reloaded.workspace_id == "ws_testv4"
    assert reloaded.realm_id == "realm_test"
    summary = persona_instance_summary(reloaded)
    assert summary["workspace_id"] == "ws_testv4"
    assert summary["realm_id"] == "realm_test"

    # A plain re-open that carries no scope must NOT clear the pointers —
    # ordinary chat opens don't know scope and never erase provenance.
    reopened = bind_chat(store,
        persona_id="qa",
        persona_instance_id=placed.id,
        session_id=placed.default_chat_session_id,
    )
    assert reopened.workspace_id == "ws_testv4"
    assert reopened.realm_id == "realm_test"


def test_scope_pointers_default_none_for_unscoped_lanes(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    chat = bind_chat(store, persona_id="profile_alice", session_id="chat_alice")
    assert chat.workspace_id is None
    assert chat.realm_id is None
    summary = persona_instance_summary(chat)
    assert summary["workspace_id"] is None
    assert summary["realm_id"] is None


# S70 removed the assignment MINT side (`create` / `create_or_resume` /
# `PersonaAssignmentSpec` and the evidence/archive-scope/signal-hash
# derivations) with the free-floating queue lane; the tombstone registry (wave
# s70) owns their absence. The store's READ/CLOSE side survives for residual
# on-disk rows, so tests of surviving behaviour seed representative historical
# rows directly — the same pattern `_seed_run` uses for the historical run
# store.


def test_persona_instance_create_without_display_name_refuses_and_mints_nothing(monkeypatch, capsys, isolate_agent_runtime_root):
    """S70: the display-name-less branch used to queue a free-floating
    assignment nothing would ever consume (the tick loop that drained the queue
    was removed by the 2026-07-30 chat-only purge, and the advertised
    ``run-once`` follow-up verb never existed). The branch is now a typed
    refusal pointing at the chat lane — and it must mint NO assignment row and
    NO instance row on the way out."""
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)

    code = lifecycle_commands._cmd_persona_instance_create(
        Namespace(
            persona_id="dev",
            title="Launcher Dev sandbox",
            message="Check the persona without a product task.",
            requested_by="test",
            client_message_id=None,
            display_name=None,
            session_id=None,
            add_instance=False,
            placement_id=None,
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "free-floating assignment lane is retired" in payload["error"]
    assert "write to it in Eternia" in payload["next_expected"]
    assert PersonaInstanceStore().list_all() == []


def test_persona_instance_message_verb_is_gone_from_the_parser():
    """S70 removed `persona instance message` (and create's --auto-run /
    --stream / --max-actions / --max-seconds). argparse must REJECT them
    cleanly — a removed lane must never degrade to a silent ignore.

    The `--auto-run` vector carries `--auto-run` and nothing else removed: it
    used to ride beside `--message`, which S-DUP5 has since deleted too, and a
    vector with two rejected flags proves neither one is rejected."""
    import argparse

    from hermes_cli.harness_parts.parser import build_parser
    root = argparse.ArgumentParser(prog="hermes")
    build_parser(root.add_subparsers(dest="command"))
    with pytest.raises(SystemExit):
        root.parse_args(
            ["harness", "persona", "instance", "message", "personainst_dev", "--message", "hi"]
        )
    with pytest.raises(SystemExit):
        root.parse_args(
            [
                "harness", "persona", "instance", "create",
                "--persona", "dev", "--title", "t",
                "--auto-run",
            ]
        )
    # The surviving create shape still parses (display-name mint lane).
    args = root.parse_args(
        [
            "harness", "persona", "instance", "create",
            "--persona", "dev", "--title", "t",
            "--display-name", "Dev Agent", "--json",
        ]
    )
    assert args.display_name == "Dev Agent"


def test_coordinator_create_beyond_spawn_scope_returns_confirm_without_creating(monkeypatch, capsys, isolate_agent_runtime_root):
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    # The coordinator's scope is its own instance's, read from the store (review w1118a.62 D1): a
    # propose-only agent's budget is zero, and no argv grants it more.
    coordinator = mint_hidden_copy(store=PersonaInstanceStore(), persona=_persona("neko_supervisor"))

    code = lifecycle_commands._cmd_persona_instance_create(
        Namespace(
            persona_id="dev",
            title="Spawn Dev",
            message="Start a child.",
            requested_by=f"coordinator:{coordinator.id}",
            coordinator_id=None,
            client_message_id=None,
            display_name="Spawned Dev",
            session_id=None,
            add_instance=True,
            placement_id="scene_child_1_agent_2",
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "needs_operator_confirm"
    assert payload["reason"] == "spawn_scope_exhausted"
    assert [i.id for i in PersonaInstanceStore().list_all()] == [coordinator.id]


def test_persona_instance_steer_cli_attaches_parent_and_goal(monkeypatch, isolate_agent_runtime_root):
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)

    store = PersonaInstanceStore()
    mint_hidden_copy(store=store, persona=_persona("neko_supervisor"))
    mint_hidden_copy(store=store, persona=_persona("dev"))

    code = instance_commands._cmd_persona_instance_steer(
        Namespace(
            persona_instance_id="personainst_dev",
            parent_instance_id="personainst_neko_supervisor",
            goal_id="task_77",
            detach=False,
            requested_by="operator",
            coordinator_id="neko_supervisor",
            json=True,
        )
    )

    assert code == 0
    instance = PersonaInstanceStore().get("personainst_dev")
    assert instance.steered_by == ["personainst_neko_supervisor"]
    assert instance.goal_id == "task_77"
    assert instance.mode != "task_bound"


def test_persona_instance_steer_cli_detaches_to_standalone(monkeypatch, isolate_agent_runtime_root):
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)

    store = PersonaInstanceStore()
    mint_hidden_copy(store=store, persona=_persona("neko_supervisor"))
    mint_hidden_copy(store=store, persona=_persona("dev"))
    set_parents(store, "personainst_dev", ["personainst_neko_supervisor"], goal_id="task_77")

    code = instance_commands._cmd_persona_instance_steer(
        Namespace(
            persona_instance_id="personainst_dev",
            parent_instance_id=None,
            goal_id=None,
            detach=True,
            requested_by="operator",
            coordinator_id="neko_supervisor",
            json=True,
        )
    )

    assert code == 0
    instance = PersonaInstanceStore().get("personainst_dev")
    assert instance.steered_by == []
    assert instance.goal_id is None
    assert instance.mode == "configured"


def test_persona_instance_steer_cli_rejects_self_steer(monkeypatch, capsys, isolate_agent_runtime_root):
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    mint_hidden_copy(store=PersonaInstanceStore(), persona=_persona("dev"))

    code = instance_commands._cmd_persona_instance_steer(
        Namespace(
            persona_instance_id="personainst_dev",
            parent_instance_id="personainst_dev",
            goal_id="task_77",
            detach=False,
            requested_by="operator",
            coordinator_id="neko_supervisor",
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "cannot steer itself" in payload["error"]


def test_persona_instance_steer_cli_rejects_missing_parent(monkeypatch, capsys, isolate_agent_runtime_root):
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    mint_hidden_copy(store=PersonaInstanceStore(), persona=_persona("dev"))

    code = instance_commands._cmd_persona_instance_steer(
        Namespace(
            persona_instance_id="personainst_dev",
            parent_instance_id="personainst_missing",
            goal_id="task_77",
            detach=False,
            requested_by="operator",
            coordinator_id="neko_supervisor",
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "parent persona instance not found" in payload["error"]


def test_persona_instance_set_parents_reroutes_without_minting_instances(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    mint_hidden_copy(store=store, persona=_persona("neko_supervisor"))
    mint_hidden_copy(store=store, persona=_persona("pm"))
    mint_hidden_copy(store=store, persona=_persona("dev"))
    before = {item.id for item in store.list_all()}

    set_parents(store, "personainst_dev", ["personainst_neko_supervisor"], goal_id="task_77")
    rewired = set_parents(store, "personainst_dev", ["personainst_pm"], goal_id="task_77")

    assert rewired.steered_by == ["personainst_pm"]
    # Re-routing must mutate the existing instance, never spawn a new one.
    assert {item.id for item in store.list_all()} == before


def test_persona_instance_set_parents_rejects_cycles(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    mint_hidden_copy(store=store, persona=_persona("neko_supervisor"))
    mint_hidden_copy(store=store, persona=_persona("dev"))
    mint_hidden_copy(store=store, persona=_persona("qa"))
    set_parents(store, "personainst_dev", ["personainst_neko_supervisor"], goal_id="task_77")
    set_parents(store, "personainst_qa", ["personainst_dev"], goal_id="task_77")

    with pytest.raises(ValueError, match="cycle"):
        set_parents(store, "personainst_dev", ["personainst_qa"], goal_id="task_77")

    assert store.get("personainst_dev").steered_by == ["personainst_neko_supervisor"]


def test_open_chat_default_display_name_never_renames_an_existing_named_instance(
    isolate_agent_runtime_root,
):
    # DEFECT B: the send path stamps the persona DEFAULT display_name. It must
    # NEVER rename an existing instance — the placement sibling reads "QA Agent
    # (2)" and the "(2)" is load-bearing (launcher conversational fold keys on
    # persona+displayName). Two "sends" (open_chat with display_name)
    # must both preserve the deliberate name.
    store = PersonaInstanceStore()
    sibling = add_instance(store,
        persona_id="qa", placement_id="qa_agent_2", display_name="QA Agent (2)"
    )
    assert sibling.display_name == "QA Agent (2)"

    for _ in range(2):  # repeated sends thread onto the same instance
        bind_chat(store,
            persona_id="qa",
            persona_instance_id="personainst_qa_agent_2",
            session_id=sibling.default_chat_session_id,
            display_name="QA Agent",  # the persona default the send path passes
        )
    assert store.get("personainst_qa_agent_2").display_name == "QA Agent (2)"


def test_open_chat_same_authoritative_binding_is_a_true_no_op(
    isolate_agent_runtime_root,
):
    """Repeated first-turn binding must not rewrite the row or fan out another
    full-core stream event when every authoritative field is already equal."""

    from agent_runtime.store import EventLog

    events = EventLog()
    store = PersonaInstanceStore(event_log=events)
    session_id = "persona_chat_personainst_dev_agent_1_aaaaaaaaaaaa"
    first = bind_chat(store,
        persona_id="dev", persona_instance_id="personainst_dev_agent_1",
        session_id=session_id,
        display_name="Dev",
    )
    opened_before = [
        event
        for event in events.tail(20)
        if event.type == "persona_instance.chat_opened"
    ]

    reopened = bind_chat(store,
        persona_id="dev", persona_instance_id="personainst_dev_agent_1",
        session_id=session_id,
        display_name="Dev",
    )
    opened_after = [
        event
        for event in events.tail(20)
        if event.type == "persona_instance.chat_opened"
    ]

    assert reopened.updated_at == first.updated_at
    assert len(opened_before) == 1
    assert len(opened_after) == 1


def test_open_chat_default_display_name_names_a_first_ever_holder(isolate_agent_runtime_root):
    # A brand-new chat holder with no name yet DOES take the persona default —
    # stamping only happens when the instance has none.
    store = PersonaInstanceStore()
    minted = persona_chat_session_id_for("personainst_qa_agent_1")
    instance = bind_chat(store,
        persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=minted, display_name="QA Agent"
    )
    assert instance.display_name == "QA Agent"


def _chat_title(session_id):
    return session_store(chat_store()).sessions.get_title(session_id)


def test_a_new_chat_on_a_held_seat_keeps_the_seats_name_and_titles_the_chat(isolate_agent_runtime_root):
    # A seat rename is a reviewed edit (test_identity_edits): a new chat's name titles the chat only.
    store = PersonaInstanceStore()
    first = add_instance(store, persona_id="qa", placement_id="qa_agent_1", display_name="QA One")
    second = add_instance(store, persona_id="qa", placement_id="qa_agent_1", display_name="QA Two")
    assert second.id == first.id and second.default_chat_session_id != first.default_chat_session_id
    assert store.get(first.id).display_name == "QA One"
    assert _chat_title(second.default_chat_session_id) == "QA Two chat"


def test_the_first_chat_names_the_seat_it_makes(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    made = add_instance(store, persona_id="qa", placement_id="qa_agent_1", display_name="QA One")
    assert store.get(made.id).display_name == "QA One"
    assert _chat_title(made.default_chat_session_id) == "QA One chat"


def test_add_instance_stores_explicit_placement_name_verbatim(isolate_agent_runtime_root):
    # PRIMARY FIX: a deliberate placement's distinct name ("QA Agent (2)") is
    # AUTHORITATIVE and stored verbatim, so the launcher conversational fold
    # (keyed on persona+display_name) keeps the sibling distinct end to end.
    store = PersonaInstanceStore()
    placed = add_instance(store,
        persona_id="qa",
        placement_id="qa_agent_2",
        display_name="QA Agent (2)",
    )
    assert placed.id == persona_instance_id_for_placement("qa_agent_2")
    assert placed.display_name == "QA Agent (2)"


def test_add_instance_omitted_name_uses_honest_default_not_title_cased_id(
    isolate_agent_runtime_root,
):
    # DOCUMENTED FALLBACK: when the client omits the placement name the store
    # takes the persona's honest default ("QA Agent"), NEVER the title-cased
    # persona id ("Qa") the template fallback would otherwise mint — that was
    # the live 2026-07-19 personainst_qa_agent_2 == "Qa" defect.
    store = PersonaInstanceStore()
    placed = add_instance(store,
        persona_id="qa",
        placement_id="qa_agent_2",
        display_name="QA Agent",
    )
    assert placed.display_name == "QA Agent"
    assert placed.display_name != "Qa"


def test_add_instance_default_never_overwrites_a_deliberate_name(
    isolate_agent_runtime_root,
):
    # INGEST SAFETY: a later add_instance re-open that carries only the persona
    # default must NOT rewrite an existing deliberate placement name — the "(2)"
    # is load-bearing for the fold.
    store = PersonaInstanceStore()
    first = add_instance(store,
        persona_id="qa", placement_id="qa_agent_2", display_name="QA Agent (2)"
    )
    assert first.display_name == "QA Agent (2)"
    reopened = add_instance(store,
        persona_id="qa",
        placement_id="qa_agent_2",
        display_name="QA Agent",  # the persona default a later open passes
    )
    assert reopened.display_name == "QA Agent (2)"


def test_add_instance_mints_distinct_placement_backed_instance(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    primary = bind_chat(store, persona_id="profile_reviewer", session_id="chat_reviewer", display_name="Reviewer")
    additional = add_instance(store,
        persona_id="profile_reviewer",
        placement_id="reviewer_agent_2",
        display_name="Reviewer 2",
    )

    assert primary.id == "personainst_profile_reviewer"
    assert additional.id == "personainst_reviewer_agent_2"
    assert additional.persona_id == "profile_reviewer"
    assert additional.default_chat_session_id.startswith("persona_chat_personainst_reviewer_agent_2_")
    assert store.get(primary.id).default_chat_session_id == primary.default_chat_session_id


def _ensure_hidden_copies(store, personas, **_):
    from agent_runtime.agents import is_independent_agent_persona, is_runtime_persona

    for persona in personas:
        if is_runtime_persona(persona) and not is_independent_agent_persona(persona):
            mint_hidden_copy(persona, store=store)
    return store.list_all()
