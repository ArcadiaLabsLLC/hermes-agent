"""``agent_add_instance`` — a lead agent staffs a workspace with instances of an agent in one call.

Row ``RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE`` (review w1118a.53 D8). Done when: instances added
through the tool read ``<agent> · 2`` and carry who asked, an idle instance is reused before a new one
is placed, and the asker's spawn budget holds. Every witness is the persona-instance store, which the
tool's answer could disagree with.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.vocabulary import AutonomyLevel
from tests._downstream.split_package_source import patch_where_bound
from tests.agent_runtime.test_serve_rpc_agent_create import (
    WORKSPACE,
    _instances,
    _seed_workspace,
    dev_persona,
    qa_persona,
)


def _no_seats(_install_id):
    return frozenset()


@pytest.fixture
def lead(qa_persona, dev_persona):
    """A seated ``dev`` instance whose agent may spawn (autonomous), and its chat session."""

    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
    from agent_runtime.agents import AgentStore

    dev_persona.autonomy = AutonomyLevel.AUTONOMOUS
    AgentStore().save(dev_persona)
    _seed_workspace()
    placed = perform_agent_place({"persona_id": "dev", "workspace_id": WORKSPACE, "idempotency_key": "lead"})
    assert placed.refusal is None, placed.refusal
    return placed.result


def _add(lead_result, **args) -> dict:
    from agent_runtime.agent_requests import agent_add_instance

    return json.loads(agent_add_instance(requested_by_session=lead_result["default_chat_session_id"], **args))


def _qa_seats() -> list:
    return sorted(
        (i for i in _instances().values() if i.persona_id == "qa" and i.workspace_id == WORKSPACE),
        key=lambda i: i.display_name,
    )


def test_the_tool_places_a_numbered_instance_that_names_the_asking_instance(lead, monkeypatch):
    # Mutation: stamp ``spawned_by = "operator"`` in ``mint.mint_seated`` again (whatever asked)
    # -> the stored row's spawned_by is "operator" and the first assert reds. Drop the
    # steering half of ``PersonaInstance.record_creator`` -> the seat has no parent, red.
    from agent_runtime.agent_lifecycle import staff

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    answer = _add(lead, agent="QA Agent")

    assert answer["ok"] is True, answer
    assert answer["requested_by"] == lead["persona_instance_id"]
    assert [row["reused"] for row in answer["instances"]] == [False]
    (seat,) = _qa_seats()
    assert seat.spawned_by == lead["persona_instance_id"]
    assert seat.steered_by == [lead["persona_instance_id"]]  # the asker steers the seat it placed
    assert seat.workspace_id == WORKSPACE
    assert answer["instances"][0]["persona_instance_id"] == seat.id


def test_a_schedule_gets_a_copy_without_schedules(lead, monkeypatch):
    """``schedule_manage``'s "new_instance": an idle copy whose chat has a schedule is not handed out again."""
    from types import SimpleNamespace

    from agent_runtime.agent_lifecycle import staff
    from agent_runtime.work_schedules import schedule_store, schedule_tool

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    monkeypatch.setattr(staff, "_spawn_review", lambda _by: SimpleNamespace(ok=True))
    asking = lead["default_chat_session_id"]
    qa = _add(lead, agent="qa")["instances"][0]
    jobs = []
    monkeypatch.setattr(schedule_store, "load_all", lambda: [SimpleNamespace(chat_id=chat) for chat in jobs])
    assert schedule_tool._new_chat(qa["persona_instance_id"], asking) == qa["default_chat_session_id"]  # idle, no schedule
    jobs.append(qa["default_chat_session_id"])
    jobs.append(schedule_tool._new_chat(qa["persona_instance_id"], asking))
    # MUTATION: leave ``seated`` out of ``_new_chat`` and the second one is the first again.
    assert len(set(jobs)) == 2 == len(_qa_seats())


def _history(account: str) -> set[str]:
    from agent_runtime.chat_history import list_instance_conversations
    from agent_runtime.install_roots import ensure_install_identity, roots

    install = ensure_install_identity(roots.store_root()).install_id
    listed = list_instance_conversations({"install_id": install, "client_scope": account})
    return {row["session_id"] for row in listed["conversations"]}


def test_an_agent_adds_from_a_new_chat_as_from_its_first(lead, monkeypatch):
    # Mutation: read the asker out of the chat's id in ``request_actor`` -> the answer does not know its asker.
    from tests.agent_runtime.test_terminal_coordinator_doors import _chat

    answer = _add({**lead, "default_chat_session_id": _chat(agent=lead)}, agent="qa", workspace=WORKSPACE)

    assert answer["ok"], answer
    assert [seat.spawned_by for seat in _qa_seats()] == [lead["persona_instance_id"]]


@pytest.mark.parametrize("owned", [True, False])
def test_an_added_agents_chat_is_its_askers_accounts(lead, monkeypatch, owned):
    # Seen 2026-12-23: the chat of an agent another agent added was nobody's, so it was in no Chat history.
    from agent_runtime.agent_lifecycle import perform_agent_place, perform_agent_retire
    from agent_runtime.agent_lifecycle import staff
    from agent_runtime.chats import open_chat_writer
    from persistence.conversation.messages import NewMessage
    from tests.serve_authority import authorized_verb

    mine, other = "a" * 64, "b" * 64
    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    asker = authorized_verb(perform_agent_place, "runtime.agent.place")({
        "persona_id": "dev", "workspace_id": WORKSPACE, "idempotency_key": "mine", "client_scope": mine,
    }).result if owned else lead
    (seat,) = _add(asker, agent="qa")["instances"]
    chat = seat["default_chat_session_id"]
    with open_chat_writer(chat) as db:
        db.messages.append(chat, NewMessage(role="user", content="please look at this"))
    assert (chat in _history(mine), chat in _history(other)) == (owned, False)
    gone = authorized_verb(perform_agent_retire, "runtime.agent.retire")(
        {"persona_instance_id": seat["persona_instance_id"]})
    assert gone.refusal is None and seat["persona_instance_id"] not in _instances()
    assert (chat in _history(mine), chat in _history(other)) == (owned, False), "its chat stays when the agent goes"


def test_no_agent_is_added_from_a_chat_that_does_not_read(lead, monkeypatch):
    from agent_runtime.chat_history import agent_recall

    patch_where_bound(monkeypatch, agent_recall, "recall_reader",
                      lambda _chat: agent_recall.RecallReader(alone=True, unread=True))
    assert _add(lead, agent="qa")["reason"] == "asking_chat_unread" and _qa_seats() == []


def test_an_idle_instance_is_reused_before_a_new_one_is_placed(lead, monkeypatch):
    # Mutation: skip ``idle_instances`` in ``staff_agent_instances`` -> a second seat is placed
    # and the store holds two qa seats.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
    from agent_runtime.agent_lifecycle import staff

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    first = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "seat-1"})
    assert first.refusal is None

    answer = _add(lead, agent="qa")

    assert answer["instances"][0]["persona_instance_id"] == first.result["persona_instance_id"]
    assert answer["instances"][0]["reused"] is True
    assert len(_qa_seats()) == 1


def test_a_busy_instance_is_never_reused(lead, monkeypatch):
    # Mutation: drop the busy test in ``idle_instances`` -> the busy seat is handed back as
    # reused and no second seat is placed.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
    from agent_runtime.agent_lifecycle import staff

    first = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "seat-1"})
    busy = first.result["persona_instance_id"]
    monkeypatch.setattr(staff, "running_group_chat_seats", lambda _install: frozenset({busy}))

    answer = _add(lead, agent="qa")

    assert [row["reused"] for row in answer["instances"]] == [False]
    assert answer["instances"][0]["persona_instance_id"] != busy
    assert {seat.display_name for seat in _qa_seats()} == {"QA Agent", "QA Agent · 2"}


def test_the_spawn_budget_stops_the_rest_and_says_to_ask_the_operator(lead, monkeypatch):
    # Mutation: skip ``_spawn_review`` in the placing loop -> both seats are placed and
    # ``stopped`` is absent.
    from agent_runtime.agent_lifecycle import staff

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    # An autonomous agent's default budget is one spawn (``scope_for_persona``: max(1, 0)).
    answer = _add(lead, agent="qa", count=2)

    assert answer["ok"] is False
    assert answer["placed"] == 1
    assert answer["stopped"]["reason"] == "needs_operator_confirm"
    assert len(_qa_seats()) == 1


def test_an_agent_that_only_proposes_places_nothing(lead, dev_persona, monkeypatch):
    # Mutation: answer ``ok`` from ``_spawn_review`` -> a seat is placed for a propose-only lead.
    from agent_runtime.agent_lifecycle import staff
    from agent_runtime.agents import AgentStore

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    dev_persona.autonomy = AutonomyLevel.PROPOSE_ONLY
    AgentStore().save(dev_persona)

    answer = _add(lead, agent="qa", count=2)

    assert answer["stopped"]["budget_reason"] == "spawn_scope_exhausted"
    assert _qa_seats() == []


def test_a_shipped_leads_refusal_names_the_setting_and_what_was_left(lead, dev_persona, monkeypatch):
    # RT-A-SHIPPED-LEAD-AGENT-CANNOT-ADD-ANY-INSTANCE-WITHOUT-ASKING-YOU, RULED (b): the zero budget
    # stays; the refusal says which settings grant one and how many seats are still wanted.
    # Mutation: answer the old fixed sentence from ``staff_agent_instances`` -> no ``settings`` or
    # ``still_wanted`` and the message names neither setting; the asserts red.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
    from agent_runtime.agent_lifecycle import staff
    from agent_runtime.agents import AgentStore

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    dev_persona.autonomy = AutonomyLevel.PROPOSE_ONLY
    AgentStore().save(dev_persona)
    idle = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "seat-1"})
    assert idle.refusal is None

    stopped = _add(lead, agent="qa", count=3)["stopped"]

    assert stopped["still_wanted"] == 2  # one idle seat reused, two more wanted
    assert stopped["settings"] == {"autonomy": "propose_only", "max_spawns": 0, "spawns_used": 0}
    assert "autonomy is propose_only" in stopped["message"]
    assert "agent_runtime.coordinator_permissions.max_spawns" in stopped["message"]
    assert "the other 2" in stopped["message"]


def test_an_autonomous_leads_refusal_names_its_budget(lead, monkeypatch):
    from agent_runtime.agent_lifecycle import staff

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)

    stopped = _add(lead, agent="qa", count=2)["stopped"]

    # ``scope_for_persona``: an autonomous agent's budget is max(1, the install's max_spawns=0).
    assert stopped["settings"] == {"autonomy": "autonomous", "max_spawns": 1, "spawns_used": 1}
    assert "Your spawn budget is 1 and you have used 1" in stopped["message"]
    assert stopped["still_wanted"] == 1


def test_a_budget_of_three_places_three(lead, monkeypatch):
    # Seen in code 2026-11-20 (w1118a-hrt2): each loop turn counted the seats this call placed twice
    # (the store's ``spawned_by`` count AND the call's own), so a budget of 3 stopped after 2.
    # Mutation: add the call's placed count to ``spawns_used`` again -> two seats and a ``stopped``.
    from agent_runtime import runtime_config as runtime_config
    from agent_runtime.agent_lifecycle import staff
    from agent_runtime.runtime_config import CoordinatorPermissionConfig

    monkeypatch.setattr(staff, "running_group_chat_seats", _no_seats)
    loaded = runtime_config.load_agent_runtime_config()
    loaded.coordinator_permissions = CoordinatorPermissionConfig(max_spawns=3)
    patch_where_bound(monkeypatch, runtime_config, "load_agent_runtime_config", lambda *a, **k: loaded)

    answer = _add(lead, agent="qa", count=3)

    assert "stopped" not in answer, answer.get("stopped")
    assert answer["placed"] == 3
    assert len(_qa_seats()) == 3


def test_an_unknown_agent_or_a_bad_count_is_refused_before_any_write(lead):
    before = set(_instances())

    assert _add(lead, agent="nobody")["reason"] == "agent_not_found"
    assert _add(lead, agent="qa", count=9)["reason"] == "count_invalid"
    assert set(_instances()) == before


def test_a_read_only_chat_may_not_add_instances():
    # Mutation: name ``agent_add_instance`` in ``tool_names.READING_TOOLS`` -> a chat the
    # operator held read-only can still seat agents on the level.
    from agent_runtime.chat_tools.tool_permissions import PERMISSION_MODE_READ_ONLY, extra_blocked_tools_for_permission_mode

    assert "agent_add_instance" in extra_blocked_tools_for_permission_mode(PERMISSION_MODE_READ_ONLY)
