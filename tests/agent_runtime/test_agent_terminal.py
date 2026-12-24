"""What ``hermes harness`` lets an agent's terminal do, through the command as an install runs it."""

from __future__ import annotations

import argparse
import json

import pytest

from agent_runtime.chat_turn import TURN_AUTHORITY_ENV
from tests.agent_runtime.event_rows import newest_events
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, dev_persona, qa_persona
from tests.agent_runtime.test_terminal_coordinator_doors import _chat, seat

PERSONS = {
    "auth_commands._cmd_auth_set_key": ["auth", "set-key", "openrouter", "--stdin"],
    "persona.inspect_commands._cmd_persona_permission_set": [
        "persona", "permission", "set", "dev", "--session-id", "s", "--mode", "unbounded",
        "--reason", "r"],
    "realm_commands._cmd_realm_sync_publish": ["realm", "sync", "publish", "realm_x", "--yes"],
    "workspace_commands._cmd_workspace_delete": ["workspace", "delete", WORKSPACE, "--yes"],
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
    """Mutation: drop the ``ASKS_THE_PERSON`` arm in ``agent_at_the_terminal``."""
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


def test_a_turns_shell_that_names_no_chat_runs_nothing(seat, capsys, monkeypatch):
    """Mutation: drop the token arm in ``agent_at_the_terminal`` -> the workspace is renamed as if you did it."""
    from agent_runtime.store import WorkspaceStore

    monkeypatch.setenv(TURN_AUTHORITY_ENV, "tok")
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    before = WorkspaceStore().get(WORKSPACE).name
    code, refused = _run(["workspace", "rename", WORKSPACE, "Renamed"], capsys)
    assert code != 0 and refused["error"]["code"] == "needs_operator_confirm"
    assert WorkspaceStore().get(WORKSPACE).name == before


def test_what_an_agents_terminal_changes_names_that_agent(seat, capsys, monkeypatch):
    """A change is recorded under the agent; a read, a dry run and what you change yourself are not. Mutation: skip
    ``record_agent_change`` in ``_harness_entry``."""
    lead = seat[0]["persona_instance_id"]
    rename = ["workspace", "rename", WORKSPACE]

    def changes():
        return [event.payload for event in newest_events(200) if event.type == "agent.terminal_change"]

    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    assert _run([*rename, "Yours"], capsys)[0] == 0
    monkeypatch.setenv("HERMES_SESSION_ID", _chat(agent=seat[0]))
    assert _run(["workspace", "show", WORKSPACE], capsys)[0] == 0
    assert _run(["office", "set-folders", "--workspace", WORKSPACE, "--folders", "a", "--dry-run"], capsys)[0] == 0
    assert changes() == []
    assert _run([*rename, "Theirs"], capsys)[0] == 0
    assert changes() == [{"actor": lead, "command": "workspace rename"}]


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
