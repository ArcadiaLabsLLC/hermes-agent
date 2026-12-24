"""A press you make in Eternia acts as you, even after an agent was built in the same serve.

Row ``RT-FU-AN-ETERNIA-PRESS-AFTER-A-CHAT-TURN-IS-JUDGED-AS-THAT-CHATS-AGENT`` (review w1118a.67 D2,
ruling (a)). The CLI coordinator doors read the asker from ``HERMES_SESSION_ID`` (``terminal_request_actor``), and an
agent's build publishes its session process-wide (``agent_init._publish_session_id`` writes ``os.environ``). The serve
binds the session of its asker, or none, for every request it runs.

Real serve, real CLI handlers for create and retire. Killing mutation: drop ``scoped_current_session_id`` in
``ArgvLanes._dispatch_guarded`` -> the create asks you to confirm (``needs_operator_confirm``), red.
"""

from __future__ import annotations

import json

from agent_runtime.vocabulary import AutonomyLevel
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_serve_socket_lane import client, running_serve
from tests.agent_runtime.test_serve_rpc_agent_create import (
    WORKSPACE,
    _instances,
    dev_persona,
    qa_persona,
)
from tests.agent_runtime.test_terminal_coordinator_doors import _lead, _parser, _qa_seats

def _serve_dispatch(session_id: str, seen: dict):
    """The serve's dispatch: the process as an agent build leaves it, the persona doors as the CLI runs them."""

    def dispatch(argv: list[str]) -> int:
        from agent.agent_init import _publish_session_id
        from hermes_cli.harness_parts.persona.chat_coordinator import terminal_request_actor
        import os

        tail = argv[1:]
        if tail == ["build"]:
            _publish_session_id(session_id)  # what an agent built in this process leaves behind
            seen["left"] = os.environ.get("HERMES_SESSION_ID")
            return 0
        if tail[:3] == ["persona", "instance", "steer"]:
            seen["steer"] = terminal_request_actor()  # the asker the steer door reviews
            return 0
        args = _parser().parse_args([*argv, "--json"])
        return args.func(args)

    return dispatch


def _send(connection, rid: str, argv: list[str]) -> tuple[int, dict | None]:
    connection.send({"id": rid, "argv": argv})
    lines: list[str] = []
    while True:
        frame = connection.read_frame()
        assert frame is not None, f"connection closed before {rid}'s exit"
        if frame.get("event") == "line":
            lines.append(frame["line"])
        elif frame.get("event") == "exit":
            raw = "\n".join(lines)
            return frame["code"], (json.loads(raw[raw.index("{"): raw.rindex("}") + 1]) if "{" in raw else None)


def test_a_press_after_a_chat_turn_acts_as_you(qa_persona, dev_persona, monkeypatch):
    # The live incident: a propose-only lead (zero budget) ran a turn; your presses come after it.
    monkeypatch.setenv("HERMES_SESSION_ID", "")  # records "was unset", so teardown removes the turn's write
    monkeypatch.delenv("HERMES_SESSION_ID")  # restored after the turn's process-wide write
    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")

    lead = _lead(dev_persona, AutonomyLevel.PROPOSE_ONLY)
    placed = perform_agent_place({"persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "yours"})
    assert placed.refusal is None, placed.refusal
    yours = placed.result["persona_instance_id"]
    seen: dict = {}
    create = ["harness", "persona", "instance", "create", "--persona", "qa", "--title", "QA Two",
              "--display-name", "QA Two", "--add-instance", "--workspace", WORKSPACE]

    with running_serve(dispatch=_serve_dispatch(lead["default_chat_session_id"], seen), pool_size=1) as handle:
        with client(handle, name="launcher") as (connection, _hello):
            assert _send(connection, "turn", ["harness", "build"])[0] == 0
            created = _send(connection, "create", create)
            steer = _send(connection, "steer", ["harness", "persona", "instance", "steer", yours])
            retired = _send(connection, "retire", ["harness", "persona", "instance", "retire", yours])

    assert seen["left"] == lead["default_chat_session_id"]
    assert created[0] == 0, created[1]
    (seat,) = [i for i in _qa_seats() if i.id != yours]
    assert seat.spawned_by in (None, "operator"), seat.spawned_by
    assert steer[0] == 0 and seen["steer"] == "operator"
    assert retired[0] == 0, retired[1]
    assert yours not in _instances()


def test_a_relayed_command_acts_in_the_chat_its_token_was_lent_for(qa_persona, dev_persona, monkeypatch):
    """An agent's shell that names another agent's chat, or none, still acts as itself, and as nobody once its turn has
    ended; no token is lent for a turn that names no chat. Mutations, in
    ``_dispatch_argv_request``: let ``CALLER_UNKNOWN`` through; read ``turn_session`` off the frame."""
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    lead = _lead(dev_persona, AutonomyLevel.PROPOSE_ONLY)
    seen: dict = {}

    def asked(connection, frame):
        connection.send({"id": "a", **frame})
        while (answer := connection.read_frame()).get("event") not in ("exit", "error", None):
            pass
        return answer

    def lent(connection, **params):
        return asked(connection, {"jsonrpc": "2.0", "method": "runtime.gateway.turn_token",
                                  "params": {"origin": "local", **params}})

    def steer(connection, **frame):
        seen.pop("steer", None)
        answer = asked(connection, {"argv": ["harness", "persona", "instance", "steer", "x"], **frame})
        return seen.get("steer"), answer.get("error")

    with running_serve(dispatch=_serve_dispatch("unused", seen), pool_size=1) as handle:
        with client(handle, name="shell") as (shell, _hello):
            with client(handle, name="turn") as (turn, _hello):
                assert "error" in lent(turn)
                token = lent(turn, session_id=lead["default_chat_session_id"])["result"]["token"]
                for named in ({}, {"turn_session": ""}, {"turn_session": "another-agents-chat"}):
                    assert steer(shell, turn_authority=token, **named) == (lead["persona_instance_id"], None)
                # One that stands for nobody (a guest's turn, another agent's request) relays nothing.
                nobodys = lent(turn, origin="nobody", session_id=lead["default_chat_session_id"])["result"]["token"]
                assert steer(shell, turn_authority=nobodys) == (None, "turn_authority_invalid")
            wait_for(lambda: steer(shell, turn_authority=token) == (None, "turn_authority_invalid"), 5)
