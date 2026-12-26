"""What ``hermes harness`` lets an agent's terminal do, through the command as an install runs it."""

from __future__ import annotations

import argparse
import json
from contextlib import contextmanager

import pytest

from agent_runtime.chat_turn import TURN_AUTHORITY_ENV
from agent_runtime.serve import turn_chat
from agent_runtime.vocabulary import AutonomyLevel
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.event_rows import newest_events
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, dev_persona, qa_persona
from tests.agent_runtime.test_serve_socket_lane import client, running_serve
from tests.agent_runtime.test_terminal_coordinator_doors import _chat, seat

PERSONS = {
    "auth_commands._cmd_auth_set_key": ["auth", "set-key", "openrouter", "--stdin"],
    "persona.inspect_commands._cmd_persona_permission_set": [
        "persona", "permission", "set", "dev", "--session-id", "s", "--mode", "unbounded",
        "--reason", "r"],
    "realm_commands._cmd_realm_sync_publish": ["realm", "sync", "publish", "realm_x", "--yes"],
    "workspace_commands._cmd_workspace_delete": ["workspace", "delete", WORKSPACE, "--yes"],
    "workspace_commands._cmd_workspace_archive": ["workspace", "archive", WORKSPACE, "--yes"],
    "workspace_commands._cmd_workspace_unarchive": ["workspace", "unarchive", WORKSPACE],
    "workspace_commands._cmd_workspace_move_realm": ["workspace", "move-realm", WORKSPACE, "realm_x"],
    "realm_commands._cmd_realm_archive": ["realm", "archive", "realm_x"],
    "realm_commands._cmd_realm_adopt": ["realm", "adopt"],
    "realm_commands._cmd_realm_unarchive": ["realm", "unarchive", "realm_x"],
    "realm_commands._cmd_realm_bind_server": ["realm", "bind-server", "realm_x", "server_x"],
    "realm_commands._cmd_realm_sync_remote_set": ["realm", "sync", "remote", "set", "realm_x", "https://example.test/r"],
    "realm_commands._cmd_realm_sync_remote_clear": ["realm", "sync", "remote", "clear", "realm_x"],
    "office._cmd_office_resolve_conflict": [
        "office", "resolve-conflict", "--actor", "a", "--review-version", "1", "--take", "local"],
    "agent_commands._cmd_agent_set_profile": ["agent", "set-profile", "dev", "--profile", "p"],
    "skills_commands._cmd_skills_delete": ["skills", "delete", "s"],
    "skills_commands._cmd_skills_link_external": ["skills", "link-external"],
    "roots_commands._cmd_roots_set": ["roots", "set", "r", "/tmp"],
    "roots_commands._cmd_roots_unset": ["roots", "unset", "r"],
}


def _run(argv: list[str], capsys) -> tuple[int, dict]:
    from hermes_cli.harness_parts.entry import setup_harness_parser

    root = argparse.ArgumentParser(prog="hermes")
    setup_harness_parser(root.add_subparsers(dest="command").add_parser("harness"))
    args = root.parse_args(["harness", *argv])
    try:
        code = args.func(args)
    except SystemExit as exc:
        code = exc.code
    raw = capsys.readouterr().out
    return code, json.loads(raw[raw.index("{"):]) if "{" in raw else {}


@pytest.mark.parametrize("door", PERSONS)
def test_what_only_the_person_decides_is_refused_in_an_agents_terminal(door, seat, capsys, monkeypatch):
    """Mutation: drop the ``ASKS_THE_PERSON`` arm in ``_asking_agent``."""
    ran = []

    def handler(args):
        ran.append(args)
        return 0

    module, handler.__name__ = door.rsplit(".", 1)
    monkeypatch.setattr(f"hermes_cli.harness_parts.{module}.{handler.__name__}", handler)
    for chat in (_chat(agent=seat[0]), "local-in-no-store"):
        monkeypatch.setenv("HERMES_SESSION_ID", chat)
        code, refused = _run(PERSONS[door], capsys)
        assert (code != 0, refused["error"]["code"], ran) == (True, "needs_operator_confirm", [])
        assert "ask the person you work for" in refused["error"]["message"]
    for chat in (_chat(source="cli", session_id="20261224_120000_abcdef03"), ""):  # your chat, your shell or Eternia
        monkeypatch.setenv("HERMES_SESSION_ID", chat)
        assert _run(PERSONS[door], capsys)[0] == 0
    assert len(ran) == 2


def _changes() -> list[dict]:
    return [event.payload for event in newest_events(200) if event.type == "agent.terminal_change"]


def _workspace() -> str:
    from agent_runtime.store import WorkspaceStore

    return WorkspaceStore().get(WORKSPACE).name


@contextmanager
def _turn_in(serve, chat: str, origin: str = "local"):
    """The token the serve lends a turn in *chat*, as long as the turn's own connection is open."""
    with client(serve, name="turn") as (connection, _hello):
        connection.send({"jsonrpc": "2.0", "id": "lend", "method": "runtime.gateway.turn_token",
                         "params": {"origin": origin, "session_id": chat}})
        while (answer := connection.read_frame()).get("id") != "lend":
            pass
        yield answer["result"]["token"]


def test_a_turns_shell_acts_in_the_chat_its_token_was_lent_for(seat, capsys, monkeypatch):
    """Whatever chat the shell names; once the turn has ended, or with no serve, it changes nothing and still reads.
    Mutations: keep the shell's word in ``run_at_the_terminal``; keep the token past the turn in ``TurnRequesters.drop``."""
    agents, yours = _chat(agent=seat[0]), _chat(source="cli", session_id="20261224_120000_abcdef04")
    rename = ["workspace", "rename", WORKSPACE]

    def changes_nothing(token):
        monkeypatch.setenv(TURN_AUTHORITY_ENV, token)
        name = _workspace()
        code, _ = _run([*rename, "Nobody's"], capsys)  # the serve in this process takes what is printed
        assert (code != 0, _workspace()) == (True, name)
        assert _run(["workspace", "show", WORKSPACE], capsys)[0] == 0

    with running_serve() as serve:
        with _turn_in(serve, agents) as token:
            monkeypatch.setenv(TURN_AUTHORITY_ENV, token)
            for named in ("", yours, "local-in-no-store"):
                monkeypatch.setenv("HERMES_SESSION_ID", named)
                assert _run([*rename, f"Theirs {named}"], capsys)[0] == 0
                assert _run(PERSONS["workspace_commands._cmd_workspace_delete"], capsys)[0] != 0
        assert _changes() == [{"actor": seat[0]["persona_instance_id"], "command": "workspace rename"}] * 3
        monkeypatch.setenv("HERMES_SESSION_ID", yours)
        wait_for(lambda: turn_chat(token) == ("", ""), 5)  # the serve hears the closed connection on its own thread
        changes_nothing(token)
        with _turn_in(serve, yours) as token:  # a turn in the chat of your own terminal is yours
            monkeypatch.setenv(TURN_AUTHORITY_ENV, token)
            monkeypatch.setenv("HERMES_SESSION_ID", agents)
            assert _run([*rename, "Yours"], capsys)[0] == 0
        with _turn_in(serve, yours, "nobody") as token:  # but not one a guest or another agent started there
            changes_nothing(token)
        with _turn_in(serve, agents, "nobody") as token:  # nor may that one name another's chat
            monkeypatch.setenv(TURN_AUTHORITY_ENV, token)
            monkeypatch.setenv("HERMES_SESSION_ID", yours)
            assert _run([*rename, "Theirs"], capsys)[0] == 0
    changes_nothing(token)
    assert [change["actor"] for change in _changes()] == [seat[0]["persona_instance_id"]] * 4


def test_a_turn_with_no_token_is_never_the_person(seat, capsys, monkeypatch):
    """A script an agent runs, a turn begun with no serve: with no chat, or the person's, nothing changes;
    in the agent's own it is recorded. Mutation: drop the lineage check in ``run_at_the_terminal``."""
    from agent.turn_lineage import TURN_LINEAGE_ENV

    monkeypatch.setenv(TURN_LINEAGE_ENV, "1")
    name = _workspace()
    for named in ("", _chat(source="cli", session_id="20261224_120000_abcdef05")):
        monkeypatch.setenv("HERMES_SESSION_ID", named)
        for argv in (["workspace", "rename", WORKSPACE, "X"], *PERSONS.values()):
            code, refused = _run(argv, capsys)
            assert (code != 0, refused["error"]["code"]) == (True, "needs_operator_confirm"), argv
        assert _run(["workspace", "show", WORKSPACE], capsys)[0] == 0
    assert _workspace() == name
    monkeypatch.setenv("HERMES_SESSION_ID", _chat(agent=seat[0]))
    assert _run(["workspace", "rename", WORKSPACE, "Theirs"], capsys)[0] == 0
    assert [change["actor"] for change in _changes()] == [seat[0]["persona_instance_id"]]


def test_what_an_agents_terminal_changes_names_that_agent(seat, capsys, monkeypatch):
    """A change is recorded under the agent; a read, a dry run and what you change yourself are not. Mutation: skip
    ``_record`` in ``run_at_the_terminal``."""
    lead = seat[0]["persona_instance_id"]
    rename = ["workspace", "rename", WORKSPACE]

    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    assert _run([*rename, "Yours"], capsys)[0] == 0
    monkeypatch.setenv("HERMES_SESSION_ID", _chat(agent=seat[0]))
    assert _run(["workspace", "show", WORKSPACE], capsys)[0] == 0
    assert _run(["office", "set-folders", "--workspace", WORKSPACE, "--folders", "a", "--dry-run"], capsys)[0] == 0
    assert _changes() == []
    assert _run([*rename, "Theirs"], capsys)[0] == 0
    assert _changes() == [{"actor": lead, "command": "workspace rename"}]


@pytest.mark.parametrize("autonomy", [AutonomyLevel.PROPOSE_ONLY, AutonomyLevel.AUTONOMOUS])
def test_an_agent_adds_and_removes_agents_as_its_autonomy_says(autonomy, seat, dev_persona, capsys, monkeypatch):
    """One that only proposes asks; one with a budget adds, and still asks before it takes out whom you placed."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.office import OfficeStore
    from agent_runtime.store import WorkspaceStore

    lead, theirs = seat
    dev_persona.autonomy = autonomy
    AgentStore().save(dev_persona)
    may = autonomy is AutonomyLevel.AUTONOMOUS
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    assert _run(["workspace", "add-agent", WORKSPACE, "qa"], capsys)[0] == 0
    remove = ["workspace", "remove-agent", WORKSPACE, "qa", "--yes"]
    with monkeypatch.context() as terminal:
        terminal.setenv("HERMES_SESSION_ID", _chat(agent=lead))
        code, refused = _run(remove, capsys)
        assert (code != 0, refused["error"]["code"]) == (True, "needs_operator_confirm")
        assert "qa" in WorkspaceStore().get(WORKSPACE).agent_ids
    assert _run(remove, capsys)[0] == 0  # you take it out yourself
    OfficeStore().remove_actor(WORKSPACE, theirs["actor_key"])
    monkeypatch.setenv("HERMES_SESSION_ID", _chat(agent=lead, session_id="local-0123456789abcdef0123456789abcde0"))
    for argv in (["workspace", "add-agent", WORKSPACE, "qa"],
                 ["office", "actor-restore", "--workspace", WORKSPACE, "--actor", theirs["actor_key"]]):
        code, answer = _run(argv, capsys)
        assert code == 0 if may else answer["error"]["code"] == "needs_operator_confirm", (argv, answer)
    assert ("qa" in WorkspaceStore().get(WORKSPACE).agent_ids) is may
    assert [change["command"] for change in _changes()] == ["workspace add agent", "office actor restore"] * may


def test_a_move_from_an_agents_terminal_names_that_agent(seat, capsys, monkeypatch):
    """Whatever the agent calls itself; Eternia's own save keeps the name it gives. Mutation: write the typed
    ``--updated-by``."""
    from agent_runtime.office import OfficeStore, office_actor_row

    lead, theirs = seat
    row = office_actor_row(OfficeStore().get_actor(WORKSPACE, theirs["actor_key"]))
    move = ["office", "actor-upsert", "--workspace", WORKSPACE, "--updated-by", "launcher", "--actor-json"]

    def moved(x: int) -> str:
        row["items"][0]["position"] = [x, 1]
        body = {key: row[key] for key in ("persona_id", "persona_instance_id", "items")}
        code, answer = _run([*move, json.dumps(body)], capsys)
        assert code == 0, answer
        return OfficeStore().get_actor(WORKSPACE, theirs["actor_key"]).updated_by

    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    assert moved(7) == "launcher"
    monkeypatch.setenv("HERMES_SESSION_ID", _chat(agent=lead))
    assert moved(9) == lead["persona_instance_id"]
