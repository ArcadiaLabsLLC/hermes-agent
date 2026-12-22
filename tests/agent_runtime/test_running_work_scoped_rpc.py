"""``runtime.work.running.scoped``: Eternia follows a chat's, agent's or workspace's running work with one call.

Driven through the serve dispatcher over turns written to the real turn journal, so each answer is
what Eternia's running-work capability and the boards' live runs get, with no snapshot frame:
a running turn, an ended one (kept a while, with its outcome) and another workspace's.
"""

from __future__ import annotations

from contextlib import ExitStack

import pytest

from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.serve import serve_rpc
from agent_runtime.vocabulary import REASON_SCOPE_DENIED
from agent_runtime.vocabulary import UNKNOWN_CALLER
from agent_runtime.running_work import lanes_chat_turn, lanes_delegation, lanes_dispatch, lanes_process, ownership, surface
from agent_runtime.running_work import RowContext
from agent_runtime.running_work import work_row
from agent_runtime.running_work.running.rows import _source
from agent_runtime.serve import ERR_INVALID_PARAMS, RpcContext

METHOD = "runtime.work.running.scoped"
WORKSPACES = {"inst-a": "ws-a", "inst-a2": "ws-a", "inst-b": "ws-b"}


def _call(params: dict | None = None, context: RpcContext | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "rw", "method": METHOD, "params": params or {}},
                                    context=context)


def _turn(held: ExitStack, instance: str, session: str, turn: str) -> None:
    from agent_runtime.chat_turn import persist_mission_chat_turn

    held.enter_context(persona_chat_root_lease(session))  # a running turn holds its chat's root lease
    persist_mission_chat_turn(session_id=session, client_message_id=turn, turn_id=turn, elements=None,
                              state="executing", write_ahead=True,
                              metadata={"persona_instance_id": instance, "root_chat_session_id": session})


def _end(session: str, turn: str) -> None:
    from agent_runtime.chat_turn import persist_mission_chat_turn

    persist_mission_chat_turn(session_id=session, client_message_id=turn, turn_id=turn, elements=None,
                              state="projected")


@pytest.fixture
def home(tmp_path, monkeypatch, isolate_agent_runtime_root):
    head = tmp_path / "home"
    head.mkdir()
    for module in (lanes_chat_turn, lanes_delegation, lanes_dispatch, lanes_process, ownership):
        if hasattr(module, "_head_home"):
            monkeypatch.setattr(module, "_head_home", lambda: (head, "test_home"))
    monkeypatch.setattr(lanes_chat_turn, "_chat_titles", lambda ids: {})
    monkeypatch.setattr(RowContext, "_read_workspace", lambda self, handle: (WORKSPACES.get(handle), None))
    with ExitStack() as held:
        yield held


@pytest.fixture
def turns(home):
    _turn(home, "inst-a", "chat-a", "turn-a-running")
    _turn(home, "inst-a", "chat-a-old", "turn-a-ended")
    _end("chat-a-old", "turn-a-ended")
    _turn(home, "inst-b", "chat-b", "turn-b-running")


def _ids(reply: dict) -> list[str]:
    return sorted(row["work_id"] for row in reply["result"]["rows"])


def test_a_workspace_answers_its_running_and_just_ended_turns_and_not_another_workspaces(turns):
    reply = _call({"workspace_id": "ws-a"})["result"]
    rows = {row["work_id"]: row for row in reply["rows"]}
    assert sorted(rows) == ["chat_turn:turn-a-ended", "chat_turn:turn-a-running"]
    running, ended = rows["chat_turn:turn-a-running"], rows["chat_turn:turn-a-ended"]
    assert running["status"] == "running" and running["owner"] == {
        "persona_id": running["owner"]["persona_id"], "persona_instance_id": "inst-a", "session_id": "chat-a"}
    assert running["workspace_id"] == "ws-a"
    assert ended["status"] == "completed" and ended["outcome"] and ended["finished_at"]
    assert reply["scope"] == {"workspace_id": "ws-a"} and reply["generated_at"] and reply["revision"]
    assert reply["sources"]["chat_turn"]["status"] == "ok"
    assert _ids(_call({"workspace_id": "ws-b"})) == ["chat_turn:turn-b-running"]
    assert _call({"workspace_id": "ws-none"})["result"]["rows"] == []


def test_a_scoped_read_counts_only_its_scope(turns):
    """``counts`` is the list's shape over the scope's own rows (``surface.running_counts``). KILLING
    MUTATION: ``running_work_in_scope`` answering ``projection["counts"]`` -> ws-a counts 3 rows, red."""
    counts = _call({"workspace_id": "ws-a"})["result"]["counts"]
    assert (counts["total"], counts["running"], counts["completed"]) == (2, 1, 1)
    assert _call({"session_id": "chat-b"})["result"]["counts"]["total"] == 1
    assert _call({"workspace_id": "ws-none"})["result"]["counts"]["total"] == 0


def test_a_row_is_lean_and_its_detail_is_the_peek(turns):
    [row] = _call({"session_id": "chat-a"})["result"]["rows"]
    for heavy in ("command", "tail_preview", "progress", "pid", "plan", "goal", "asked_by", "source_lane"):
        assert heavy not in row, heavy
    peek = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "p", "method": "runtime.work.running.peek",
                                     "params": {"work_id": row["work_id"]}})["result"]
    assert peek["row"]["work_id"] == row["work_id"] and "progress" in peek["row"]


@pytest.mark.parametrize(("params", "expected"), [
    ({"session_id": "chat-a"}, ["chat_turn:turn-a-running"]),
    ({"session_id": "chat-b"}, ["chat_turn:turn-b-running"]),
    ({"persona_instance_id": "inst-a"}, ["chat_turn:turn-a-ended", "chat_turn:turn-a-running"]),
    ({"persona_instance_id": "inst-a2"}, []),
    ({"workspace_id": "ws-a", "kind": "chat_turn"}, ["chat_turn:turn-a-ended", "chat_turn:turn-a-running"]),
    ({"workspace_id": "ws-a", "kind": "terminal"}, []),
])
def test_a_chat_or_an_agent_answers_only_its_own_work(turns, params, expected):
    assert _ids(_call(params)) == expected


def test_a_workspace_holds_the_work_its_agents_own(home, monkeypatch):
    """A terminal names no workspace of its own: it is its owner agent's workspace's."""

    def terminals(*, now, accountant):
        return [work_row(kind="terminal", stable_id="proc-1", label="npm test", status="running",
                         source_lane="durable", persona_instance_id="inst-a2", session_id="chat-a2")], _source("ok")

    monkeypatch.setattr(surface, "_COLLECTORS", (("terminal", terminals, True),))
    assert _ids(_call({"workspace_id": "ws-a"})) == ["terminal:proc-1"]
    assert _call({"workspace_id": "ws-b"})["result"]["rows"] == []


def test_with_no_scope_only_the_five_newest_answer(home):
    for index in range(7):
        _turn(home, "inst-b", f"chat-{index}", f"turn-{index}")
    rows = _call()["result"]["rows"]
    assert len(rows) == 5
    every = sorted((row["started_at"] for row in _call({"workspace_id": "ws-b"})["result"]["rows"]), reverse=True)
    assert [row["started_at"] for row in rows] == every[:5]
    assert _call()["result"]["scope"] is None


def test_a_poll_with_the_last_revision_answers_unchanged_until_a_turn_ends(turns):
    first = _call({"workspace_id": "ws-b"})["result"]
    quiet = _call({"workspace_id": "ws-b", "since_revision": first["revision"]})["result"]
    assert quiet["unchanged"] is True and "rows" not in quiet and quiet["revision"] == first["revision"]
    _end("chat-b", "turn-b-running")
    moved = _call({"workspace_id": "ws-b", "since_revision": first["revision"]})["result"]
    assert "unchanged" not in moved and moved["rows"][0]["status"] == "completed"
    assert moved["revision"] != first["revision"]


@pytest.mark.parametrize(("params", "field"), [
    ({"workspace_id": "ws-a", "session_id": "chat-a"}, "workspace_id"),
    ({"session_id": "chat-a", "persona_instance_id": "inst-a"}, "persona_instance_id"),
    ({"workspace": "ws-a"}, "workspace"),
    ({"session_id": "  "}, "session_id"),
    ({"workspace_id": 7}, "workspace_id"),
    ({"kind": "nonsense"}, "kind"),
])
def test_a_malformed_call_is_refused(home, params, field):
    error = _call(params)["error"]
    assert (error["code"], error["data"]["field"]) == (ERR_INVALID_PARAMS, field)


def test_an_unknown_kind_names_the_supported_ones(home):
    assert "chat_turn" in _call({"kind": "nonsense"})["error"]["data"]["supported"]


def test_the_console_tier_refuses_an_unknown_caller(turns):
    denied = _call({"workspace_id": "ws-a"}, RpcContext(caller=UNKNOWN_CALLER))
    assert denied["error"]["data"]["reason"] == REASON_SCOPE_DENIED


@pytest.fixture
def agent_request(home, monkeypatch):
    """chat-a sent an agent request (``dispatch:req-1``); inst-b's turn for it ran a tool call under it.

    The target turn is a real journal turn under the request's turn request id, so its
    ``parent_work_id`` is the projection's own link; the request row and the tool call are lane rows.
    chat-b's own turn is unrelated work."""

    from agent_runtime.running_work import dispatch_turn_request_id

    target = dispatch_turn_request_id("req-1")
    _turn(home, "inst-a", "chat-a", "turn-a-running")
    _turn(home, "inst-b", "chat-b-for-a", target)
    _turn(home, "inst-b", "chat-b", "turn-b-running")

    def requests(*, now, accountant):
        return [work_row(kind="dispatch", stable_id="req-1", label="ask inst-b", status="running",
                         source_lane="durable", persona_instance_id="inst-b", session_id="chat-a")], _source("ok")

    def tool_calls(*, now, accountant):
        return [work_row(kind="tool_call", stable_id=f"{target}:call-1", label="ls", status="running",
                         source_lane="live", persona_instance_id="inst-b", session_id="chat-b-for-a",
                         extra={"parent_work_id": f"chat_turn:{target}"})], _source("ok")

    monkeypatch.setattr(surface, "_COLLECTORS", (
        ("chat_turn", surface._collect_chat_turns, True), ("dispatch", requests, True),
        ("tool_call", tool_calls, True)))
    return target


def test_a_chats_scope_answers_the_agents_it_started_and_another_chats_does_not(agent_request):
    target = agent_request
    started = ["chat_turn:turn-a-running", f"chat_turn:{target}", "dispatch:req-1", f"tool_call:{target}:call-1"]
    assert _ids(_call({"session_id": "chat-a"})) == sorted(started)
    # The kind narrows after the scope: the request row still leads to the turn it started.
    assert _ids(_call({"session_id": "chat-a", "kind": "chat_turn"})) == sorted(
        ["chat_turn:turn-a-running", f"chat_turn:{target}"])
    # Down, never up: the target chat answers its turn and tool call, not the request that asked.
    assert _ids(_call({"session_id": "chat-b-for-a"})) == sorted([f"chat_turn:{target}", f"tool_call:{target}:call-1"])
    assert _ids(_call({"session_id": "chat-b"})) == ["chat_turn:turn-b-running"]
    assert _ids(_call({"persona_instance_id": "inst-a"})) == ["chat_turn:turn-a-running"]


def test_a_cycle_of_parents_answers_each_row_once(home, monkeypatch):
    def looped(*, now, accountant):
        return [work_row(kind="tool_call", stable_id=name, label=name, status="running", source_lane="live",
                         session_id=owner, extra={"parent_work_id": f"tool_call:{parent}"})
                for name, owner, parent in (("x", "chat-a", "y"), ("y", "", "x"), ("z", "", "z"))], _source("ok")

    monkeypatch.setattr(surface, "_COLLECTORS", (("tool_call", looped, True),))
    assert _ids(_call({"session_id": "chat-a"})) == ["tool_call:x", "tool_call:y"]
