"""An agent typing a coordinator verb in its terminal is held to its own settings, never to its argv.

Row ``RT-AN-AGENT-THAT-ADDS-INSTANCES-FROM-ITS-TERMINAL-SKIPS-ITS-SPAWN-BUDGET`` (review w1118a.62 D1,
ruling (a)). Seen live 2026-11-20: Neko Mission Lead (shipped, ``propose_only``, zero budget) placed
two seats by running ``hermes harness persona instance create --add-instance`` in its terminal;
nothing refused it and each seat read ``spawned_by: operator``. The CLI coordinator doors (create,
open-chat, retire, steer, update-profile, set-model) now read the asker from the terminal's chat
session (``terminal_request_actor``) and the scope only from the store and the settings
(``agent_lifecycle.staff.coordinator_scope``, the add-instance tool's own); the five argv scope flags are
gone. Every witness is the persona-instance store or the payload the door printed.
"""

from __future__ import annotations

import argparse
import json

import pytest

from agent_runtime.vocabulary import AutonomyLevel
from tests.agent_runtime.test_serve_rpc_agent_create import (
    WORKSPACE,
    _instances,
    _seed_workspace,
    dev_persona,
    qa_persona,
)

#: The flags review w1118a.62 D1 deleted: a caller may not declare its own budget or kill rights.
DELETED_SCOPE_FLAGS = (
    ("--coordinator-max-spawns", "5"),
    ("--coordinator-spawns-used", "0"),
    ("--coordinator-may-kill-own", None),
    ("--coordinator-no-kill-own", None),
    ("--coordinator-may-kill-others", None),
)


def _parser() -> argparse.ArgumentParser:
    from hermes_cli.harness_parts import parser as harness_tree

    root = argparse.ArgumentParser(prog="hermes")
    harness_tree.build_parser(root.add_subparsers(dest="command"))
    return root


def _run(argv: list[str], capsys) -> tuple[int, dict]:
    args = _parser().parse_args([*argv, "--json"])
    code = args.func(args)
    raw = capsys.readouterr().out
    return code, json.loads(raw[raw.index("{"): raw.rindex("}") + 1])


def _lead(dev_persona, autonomy: AutonomyLevel) -> dict:
    """A seated ``dev`` instance with ``autonomy``: the agent whose terminal runs the verbs."""

    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
    from agent_runtime.agents import AgentStore

    dev_persona.autonomy = autonomy
    AgentStore().save(dev_persona)
    _seed_workspace()
    placed = perform_agent_place({"persona_id": "dev", "workspace_id": WORKSPACE, "idempotency_key": "lead"})
    assert placed.refusal is None, placed.refusal
    return placed.result


def _in_terminal_of(lead: dict, monkeypatch) -> None:
    """A verb from the agent's terminal as the serve runs it once the shell relays it: the agent turn's chat session
    in scope, run for the operator who started the turn."""

    from tests.serve_authority import as_a_relayed_agent_verb
    as_a_relayed_agent_verb(monkeypatch, lead["default_chat_session_id"])


def _qa_seats() -> list:
    return [i for i in _instances().values() if i.persona_id == "qa"]


def _add_instance_argv(name: str) -> list[str]:
    # The agent names itself the operator, as an agent scripting the verb may: it changes nothing.
    return ["harness", "persona", "instance", "create", "--persona", "qa", "--title", name,
            "--display-name", name, "--add-instance", "--workspace", WORKSPACE, "--requested-by", "operator"]


def test_an_agents_terminal_add_instance_past_its_budget_is_refused(qa_persona, dev_persona, capsys, monkeypatch):
    # The live incident: a propose-only lead (zero budget) adds a seat from its terminal.
    # Mutation: drop the session read in ``chat_coordinator._coordinator_actor_id`` -> no coordinator
    # is seen, the seat is placed with exit 0 and every assert reds.
    lead = _lead(dev_persona, AutonomyLevel.PROPOSE_ONLY)
    _in_terminal_of(lead, monkeypatch)

    code, payload = _run(_add_instance_argv("QA Extra"), capsys)

    assert code == 2
    assert payload["status"] == "needs_operator_confirm"
    assert payload["coordinator_id"] == lead["persona_instance_id"]
    assert payload["settings"] == {"autonomy": "propose_only", "max_spawns": 0, "spawns_used": 0}
    assert "autonomy is propose_only" in payload["message"]
    assert "agent_runtime.coordinator_permissions.max_spawns" in payload["message"]
    assert _qa_seats() == []


def test_a_seat_placed_within_budget_names_that_agent_and_counts_against_it(qa_persona, dev_persona, capsys,
                                                                             monkeypatch):
    # An autonomous agent's budget is max(1, the install's max_spawns=0) = one seat.
    # Mutation: stamp ``coordinator_id=None`` in the create door's ``_maybe_stamp_spawned_by`` ->
    # the seat reads ``operator``, is not counted, and the second create is not refused.
    lead = _lead(dev_persona, AutonomyLevel.AUTONOMOUS)
    _in_terminal_of(lead, monkeypatch)

    first_code, _ = _run(_add_instance_argv("QA One"), capsys)
    second_code, refused = _run(_add_instance_argv("QA Two"), capsys)

    assert first_code == 0
    (seat,) = _qa_seats()
    assert seat.spawned_by == lead["persona_instance_id"]
    assert second_code == 2
    assert refused["settings"] == {"autonomy": "autonomous", "max_spawns": 1, "spawns_used": 1}
    assert "Your spawn budget is 1 and you have used 1" in refused["message"]


@pytest.mark.parametrize("how", ["--add-instance", "--independent-agent"])
def test_an_agent_added_from_a_terminal_keeps_its_chat_in_the_askers_history(qa_persona, dev_persona, capsys,
                                                                             monkeypatch, how):
    """Mutation: take the typed ``--client-scope`` in ``_cmd_persona_instance_create`` -> the chat is the other
    account's."""
    from agent_runtime.agent_lifecycle import perform_agent_place, perform_agent_retire
    from agent_runtime.chats import open_chat_writer
    from persistence.conversation.messages import NewMessage
    from tests.agent_runtime.test_agent_add_instance_tool import _history
    from tests.serve_authority import authorized_verb

    mine, other = "a" * 64, "b" * 64
    _lead(dev_persona, AutonomyLevel.AUTONOMOUS)
    asker = authorized_verb(perform_agent_place, "runtime.agent.place")({
        "persona_id": "dev", "workspace_id": WORKSPACE, "idempotency_key": "mine", "client_scope": mine}).result
    with monkeypatch.context() as terminal:
        _in_terminal_of(asker, terminal)
        argv = [how if word == "--add-instance" else word for word in _add_instance_argv("QA Own")]
        code, made = _run([*argv, "--client-scope", other], capsys)
    assert code == 0, made
    chat = made["chat_session_id"]
    with open_chat_writer(chat) as db:
        db.messages.append(chat, NewMessage(role="user", content="please look at this"))
    assert (chat in _history(mine), chat in _history(other)) == (True, False)
    gone = authorized_verb(perform_agent_retire, "runtime.agent.retire")(
        {"persona_instance_id": made["persona_instance_id"]})
    assert gone.refusal is None
    assert (chat in _history(mine), chat in _history(other)) == (True, False), "its chat stays when the agent goes"


def test_an_agents_terminal_retire_grants_itself_no_kill_rights(qa_persona, dev_persona, capsys, monkeypatch):
    # A seat another coordinator spawned; the asking agent's settings never let it kill another's.
    # The argv form is gone (argparse refuses it, pinned below), so the old attribute is handed in
    # directly, as a door that read it would see it.
    # Mutation: read may-kill rights off args again in ``_cmd_persona_instance_retire``
    # (``scope.may_kill_others = getattr(args, "coordinator_may_kill_others")``) -> the seat is
    # retired and the asserts red.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
    from hermes_cli.harness_parts.persona import instance_commands

    lead = _lead(dev_persona, AutonomyLevel.AUTONOMOUS)
    other = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "other"},
                                requested_by="personainst_some_other_lead")
    assert other.refusal is None, other.refusal
    target = other.result["persona_instance_id"]
    _in_terminal_of(lead, monkeypatch)

    code = instance_commands._cmd_persona_instance_retire(argparse.Namespace(
        persona_instance_id=target, reason="cleanup", requested_by="operator", coordinator_id=None,
        coordinator_may_kill_own=True, coordinator_may_kill_others=True, correlation_id=None, json=True))
    payload = json.loads(capsys.readouterr().out)

    assert code == 2
    assert payload["reason"] == "kill_other_not_granted"
    assert payload["permission_scope"]["may_kill_others"] is False
    assert target in _instances()


@pytest.mark.parametrize("made_by", ["operator", "bot.telegram"])
def test_an_agents_terminal_retire_of_a_seat_you_placed_asks_you(made_by, qa_persona, dev_persona, capsys, monkeypatch):
    # Before D1 an agent's terminal retire ran no coordinator review at all unless the agent declared
    # itself ``--requested-by coordinator``. Mutation: drop the session read in
    # ``_coordinator_actor_id`` -> the operator-placed seat is retired (exit 0) and this reds.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")

    lead = _lead(dev_persona, AutonomyLevel.AUTONOMOUS)
    yours = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "yours"})
    assert yours.refusal is None, yours.refusal
    target = yours.result["persona_instance_id"]
    from agent_runtime.agents import PersonaInstanceStore

    PersonaInstanceStore().patch_fields(target, spawned_by=made_by)
    _in_terminal_of(lead, monkeypatch)

    code, payload = _run(["harness", "persona", "instance", "retire", target, "--requested-by", "operator"],
                         capsys)

    assert code == 2
    assert payload["reason"] == "operator_placed_target"
    assert target in _instances()


@pytest.mark.parametrize("verb", ["steer", "update-profile"])
def test_steer_and_update_profile_review_the_terminals_agent_against_the_stores_scope(
        verb, qa_persona, dev_persona, monkeypatch):
    # Mutation: drop the session read in ``_coordinator_actor_id`` -> the review is never asked (the
    # agent named itself the operator) and ``seen`` stays empty.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
    from hermes_cli.harness_parts.persona import chat_coordinator, instance_commands

    lead = _lead(dev_persona, AutonomyLevel.PROPOSE_ONLY)
    seat = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "seat"})
    target = seat.result["persona_instance_id"]
    _in_terminal_of(lead, monkeypatch)
    seen: list[tuple] = []

    def review(action, scope, target_instance=None, *, actor, coordinator_id):
        seen.append((actor, scope))
        from agent_runtime.agents.coordinator_permissions import CoordinatorBudgetReview

        return CoordinatorBudgetReview(ok=False, needs_operator_confirm=True, reason="spy", scope=scope)

    monkeypatch.setattr(instance_commands, "review_coordinator_budget", review)
    monkeypatch.setattr(chat_coordinator, "review_coordinator_budget", review)  # update-profile's budget check
    args = argparse.Namespace(
        persona_instance_id=target, requested_by="operator", coordinator_id=None, coordinator_max_spawns=99,
        coordinator_may_kill_others=True, parent_instance_id=lead["persona_instance_id"], add_parent=None,
        remove_parent=None, set_parents=None, goal_id=None, detach=False, json=True)
    handler = {"steer": instance_commands._cmd_persona_instance_steer,
               "update-profile": instance_commands._cmd_persona_instance_update_profile}[verb]

    assert handler(args) == 2
    ((actor, scope),) = seen
    assert actor == lead["persona_instance_id"]
    assert (scope.max_spawns, scope.may_kill_own, scope.may_kill_others) == (0, False, False)


@pytest.mark.parametrize("verb", [
    ["create", "--persona", "qa", "--title", "t"],
    ["retire", "personainst_x"],
    ["steer", "personainst_x"],
    ["update-profile", "personainst_x"],
    ["set-model", "personainst_x"],
])
@pytest.mark.parametrize(("flag", "value"), DELETED_SCOPE_FLAGS)
def test_no_coordinator_door_takes_a_scope_flag(verb, flag, value):
    # Mutation: put any of the five lines back in ``common_args._add_coordinator_permission_args``
    # -> that flag parses and its rows red.
    argv = ["harness", "persona", "instance", *verb, flag, *([value] if value else [])]

    with pytest.raises(SystemExit):
        _parser().parse_args(argv)


def _desk_is_active(actor_key: str) -> bool:
    from agent_runtime.office import OfficeStore

    return OfficeStore().actor_exists(WORKSPACE, actor_key)


@pytest.mark.parametrize("local_only", [False, True], ids=["authored", "local-only"])
def test_an_agents_terminal_office_remove_of_a_seat_you_placed_asks_you(local_only, qa_persona, dev_persona, capsys,
                                                                        monkeypatch):
    # Row RT-FU-AN-AGENTS-TERMINAL-OFFICE-REMOVE-SKIPS-THE-COORDINATOR-REVIEW: the office verb archived
    # the desk with no coordinator review; ``--local-only`` is a removal too.
    # Mutation: return None at the top of ``chat_coordinator._coordinator_removal_refusal`` (the one
    # removal review, review w1118a.64 D8) -> the desk is archived (exit 0) and every assert reds.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")

    lead = _lead(dev_persona, AutonomyLevel.PROPOSE_ONLY)
    yours = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "yours"})
    assert yours.refusal is None, yours.refusal
    desk = yours.result["actor_key"]
    _in_terminal_of(lead, monkeypatch)

    code, payload = _run(["harness", "office", "actor-remove", "--workspace", WORKSPACE, "--actor", desk,
                          *(["--local-only"] if local_only else [])], capsys)

    assert code == 2
    assert payload["status"] == "needs_operator_confirm"
    assert payload["action"] == "office.actor.remove"
    assert payload["coordinator_id"] == lead["persona_instance_id"]
    assert payload["reason"] == "operator_placed_target"
    assert _desk_is_active(desk)


def test_an_agents_terminal_office_remove_of_anothers_seat_is_a_kill(qa_persona, dev_persona, capsys, monkeypatch):
    # The office verb is a KILL in the one review, not a non-restructure action it waves through.
    # Mutation: drop ``OFFICE_ACTOR_REMOVE_ACTION`` from ``coordinator_permissions.KILL_ACTIONS`` -> the
    # review answers ``non_restructure_action``, the desk is archived and the asserts red.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")

    lead = _lead(dev_persona, AutonomyLevel.AUTONOMOUS)
    other = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "other"},
                                requested_by="personainst_some_other_lead")
    assert other.refusal is None, other.refusal
    desk = other.result["actor_key"]
    _in_terminal_of(lead, monkeypatch)

    code, payload = _run(["harness", "office", "actor-remove", "--workspace", WORKSPACE, "--actor", desk], capsys)

    assert code == 2
    assert payload["reason"] == "kill_other_not_granted"
    assert _desk_is_active(desk)


def test_the_operators_shell_office_remove_is_not_asked(qa_persona, dev_persona, capsys, monkeypatch):
    # No agent session in the operator's shell: the verb archives the desk as before.
    # Mutation: in ``chat_coordinator._coordinator_removal_refusal`` replace the ``if not coordinator_id``
    # return with ``coordinator_id = coordinator_id or "neko"`` (the shell judged as an agent) -> refused, red.
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")

    _seed_workspace()
    yours = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "yours"})
    desk = yours.result["actor_key"]
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)

    code, _ = _run(["harness", "office", "actor-remove", "--workspace", WORKSPACE, "--actor", desk], capsys)

    assert code == 0
    assert not _desk_is_active(desk)


# ── realm sync revert: the third removal door (row RT-FU-AN-AGENTS-TERMINAL-REALM-SYNC-REVERT-…, D8) ──


def _realm_over_workspace(tmp_path) -> str:
    """A realm holding ``WORKSPACE`` whose pulled subtree carries the office surface and no desks.

    Every desk and instance placed after this is local-only: ``realm sync revert``'s ``archive_local``
    arm would archive it.
    """

    from agent_runtime.install_roots import roots
    from agent_runtime.office import OfficeStore
    from agent_runtime.vocabulary import to_jsonable
    from agent_runtime.store import RealmStore, WorkspaceStore
    from utils import atomic_json_write

    _seed_workspace()
    realm = RealmStore().create(name="Revert Realm")
    realm = RealmStore().get(realm.id)
    realm.workspace_ids.append(WORKSPACE)
    realm.sync_manifest_ref = str(tmp_path / "sync_repo")
    RealmStore().save(realm)
    workspace = WorkspaceStore().get(WORKSPACE)
    workspace.realm_id = realm.id
    WorkspaceStore().save(workspace)
    subtree = tmp_path / "sync_repo" / "realms" / roots.safe_path_token(realm.id)
    office_dir = subtree / "store" / "office" / roots.safe_path_token(WORKSPACE)
    atomic_json_write(office_dir / "office.json", to_jsonable(OfficeStore().get_surface(WORKSPACE)), indent=2,
                      sort_keys=True)
    return realm.id


def _place_local_seat(tmp_path) -> tuple[str, str, str]:
    """``(realm_id, desk, instance)``: an operator-placed qa seat the realm's pulled copy lacks."""

    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")

    realm_id = _realm_over_workspace(tmp_path)
    yours = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "yours"})
    assert yours.refusal is None, yours.refusal
    return realm_id, yours.result["actor_key"], yours.result["persona_instance_id"]


def _revert_argv(realm_id: str, *selection: str) -> list[str]:
    # The agent types ``--yes``, as it may: that gate was the door's only one.
    return ["harness", "realm", "sync", "revert", realm_id, *selection, "--yes"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_an_agents_terminal_realm_revert_that_would_archive_a_seat_asks_you(dry_run, qa_persona, dev_persona,
                                                                           capsys, monkeypatch, tmp_path):
    # Row RT-FU-AN-AGENTS-TERMINAL-REALM-SYNC-REVERT-ARCHIVES-AGENTS-WITH-NO-COORDINATOR-REVIEW: an agent's
    # terminal ``realm sync revert --all --yes`` archived every local-only agent and desk unreviewed.
    # Mutation: return None at the top of ``chat_coordinator._coordinator_removal_refusal`` -> the revert
    # runs (exit 0), the seat is archived and every assert reds.
    lead = _lead(dev_persona, AutonomyLevel.PROPOSE_ONLY)
    realm_id, desk, instance = _place_local_seat(tmp_path)
    _in_terminal_of(lead, monkeypatch)

    code, payload = _run(_revert_argv(realm_id, "--all", *(["--dry-run"] if dry_run else [])), capsys)

    assert code == 2
    assert payload["status"] == "needs_operator_confirm"
    assert payload["coordinator_id"] == lead["persona_instance_id"]
    assert payload["reason"] == "operator_placed_target"
    assert _desk_is_active(desk)
    assert instance in _instances()


def test_an_agents_terminal_realm_revert_that_would_archive_an_agent_asks_you(qa_persona, dev_persona, capsys,
                                                                             monkeypatch, tmp_path):
    # The instance arm alone: ``retire_replica`` is a retire, judged as one.
    # Mutation: skip the ``persona_instance`` arm in ``realm_commands._realm_revert_coordinator_refusal``
    # -> the agent is archived (exit 0) and this reds.
    lead = _lead(dev_persona, AutonomyLevel.AUTONOMOUS)
    realm_id, _desk, instance = _place_local_seat(tmp_path)
    _in_terminal_of(lead, monkeypatch)

    code, payload = _run(_revert_argv(realm_id, "--item", f"persona_instance:{WORKSPACE}:{instance}"), capsys)

    assert code == 2
    assert payload["action"] == "persona.instance.retire"
    assert payload["reason"] == "operator_placed_target"
    assert instance in _instances()


def test_an_agents_terminal_realm_revert_that_would_archive_a_desk_asks_you(qa_persona, dev_persona, capsys,
                                                                           monkeypatch, tmp_path):
    # The desk arm alone, judged on the instance the desk seats, as ``office actor-remove`` is.
    # Mutation: skip the ``office_actor`` arm in ``realm_commands._realm_revert_coordinator_refusal``
    # -> the desk is archived (exit 0) and this reds.
    lead = _lead(dev_persona, AutonomyLevel.AUTONOMOUS)
    realm_id, desk, _instance = _place_local_seat(tmp_path)
    _in_terminal_of(lead, monkeypatch)

    code, payload = _run(_revert_argv(realm_id, "--item", f"office_actor:{WORKSPACE}:{desk}"), capsys)

    assert code == 2
    assert payload["action"] == "office.actor.remove"
    assert payload["reason"] == "operator_placed_target"
    assert _desk_is_active(desk)


def test_the_operators_shell_realm_revert_is_not_asked(qa_persona, dev_persona, capsys, monkeypatch, tmp_path):
    # No agent session in the operator's shell: the revert archives the local-only seat as before.
    # Mutation: in ``chat_coordinator._coordinator_removal_refusal`` replace the ``if not coordinator_id`` return with
    # ``coordinator_id = coordinator_id or "neko"`` (the shell judged as an agent) -> refused, red.
    realm_id, desk, instance = _place_local_seat(tmp_path)
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)

    code, payload = _run(_revert_argv(realm_id, "--all"), capsys)

    assert code == 0, payload
    assert not _desk_is_active(desk)
    assert instance not in _instances()


# ── whose chat it is, for every door ──────────────────────────────────────────


def _chat(*, source="desktop", session_id=None, agent=None) -> str:
    """A saved chat as the session authority makes one, its id naming no agent; *agent*'s when it is stamped so."""

    from agent_runtime.chat_binding import stamp_chat_owner
    from persistence.conversation.sessions import NewSession
    from tests.agent_runtime.chat_seed import chat_store

    session_id = session_id or "local-0123456789abcdef0123456789abcdef"
    chat_store().sessions.create(NewSession(session_id=session_id, source=source))
    if agent is not None:
        stamp_chat_owner({"client_scope": None}, session_id=session_id, agent=("dev", agent["persona_instance_id"]))
    return session_id


def _relay_from(session_id: str, monkeypatch) -> None:
    from tests.serve_authority import as_a_relayed_agent_verb
    as_a_relayed_agent_verb(monkeypatch, session_id)


#: Each command that removes, adds or changes an agent, on the seat a person placed.
DOORS = {
    "retire": lambda seat: ["persona", "instance", "retire", seat["persona_instance_id"]],
    "office": lambda seat: ["office", "actor-remove", "--workspace", WORKSPACE, "--actor", seat["actor_key"]],
    "revert": lambda seat: _revert_argv(seat["realm"], "--all")[1:],
    "create": lambda seat: _add_instance_argv("QA Extra")[1:],
    "set-model": lambda seat: ["persona", "instance", "set-model", seat["persona_instance_id"], "--model", "m"],
    "update-profile": lambda seat: ["persona", "instance", "update-profile", seat["persona_instance_id"],
                                    "--display-name", "Renamed"],
}


@pytest.fixture
def seat(qa_persona, dev_persona, tmp_path):
    """``(lead, seat)``: an agent that only proposes, and a seat the person placed in a realm's workspace."""

    lead = _lead(dev_persona, AutonomyLevel.PROPOSE_ONLY)
    realm, desk, instance = _place_local_seat(tmp_path)
    return lead, {"realm": realm, "actor_key": desk, "persona_instance_id": instance}


def _untouched(seat: dict) -> bool:
    (kept,) = _qa_seats()
    return kept.id == seat["persona_instance_id"] and kept.display_name != "Renamed" and _desk_is_active(seat["actor_key"])


@pytest.mark.parametrize("door", ["retire", "office", "revert", "create"])
def test_a_chats_agent_is_named_by_its_record(door, seat, capsys, monkeypatch):
    # Mutation: read the agent out of the chat's id in ``request_actor`` -> the payload does not name the lead.
    lead, theirs = seat
    _relay_from(_chat(agent=lead), monkeypatch)

    code, payload = _run(["harness", *DOORS[door](theirs)], capsys)

    assert (code, payload["status"], payload["coordinator_id"]) == (
        2, "needs_operator_confirm", lead["persona_instance_id"])
    assert _untouched(theirs)


@pytest.mark.parametrize("door", DOORS)
def test_a_chat_nobody_holds_acts_for_nobody(door, seat, capsys, monkeypatch):
    # Mutation: answer ``None`` for a chat with no agent in ``chats.asking_agent`` -> every row reds.
    theirs = seat[1]
    for session_id in (_chat(), _chat(source="telegram", session_id="20261224_120000_abcdef01"), "local-in-no-store"):
        _relay_from(session_id, monkeypatch)
        code, payload = _run(["harness", *DOORS[door](theirs)], capsys)
        assert (code, payload["status"], payload["reason"]) == (2, "needs_operator_confirm", "missing_permission_scope")
        assert "Ask the person" in payload["message"]
        assert _untouched(theirs)


def test_a_chat_of_the_persons_own_terminal_acts_as_the_person(seat, capsys, monkeypatch):
    # Mutation: refuse every chat with no agent in ``chats.asking_agent`` -> the desk stays.
    theirs = seat[1]
    monkeypatch.setenv("HERMES_SESSION_ID", _chat(source="cli", session_id="20261224_120000_abcdef02"))

    code, _ = _run(["harness", *DOORS["office"](theirs)], capsys)

    assert code == 0 and not _desk_is_active(theirs["actor_key"])
