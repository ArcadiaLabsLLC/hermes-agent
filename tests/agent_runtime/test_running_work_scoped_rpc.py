"""``runtime.work.running.scoped``: Eternia follows a chat's, agent's or workspace's running work with one call.

Driven through the serve dispatcher over turns the session owner says it runs or ran, so each answer is
what Eternia's running-work capability and the boards' live runs get, with no snapshot frame:
a running turn, an ended one (kept a while, with its outcome) and another workspace's.
"""

from __future__ import annotations

from contextlib import closing
import os
import shutil
import subprocess
import sys
import time

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import REASON_SCOPE_DENIED
from agent_runtime.vocabulary import UNKNOWN_CALLER
from agent_runtime.running_work import lanes_chat_turn, lanes_delegation, lanes_dispatch, lanes_process, ownership, surface
from agent_runtime.running_work.running import lanes_schedule
from agent_runtime.running_work.running.lanes_schedule import unnamed_scheduled_run
from agent_runtime.running_work.running.scoped import running_work_in_scope
from agent_runtime.turn_requests.run_record import SentMessage
from agent_runtime.running_work import RowContext
from agent_runtime.running_work import work_row
from agent_runtime.running_work.running.rows import _source
from agent_runtime.serve_methods import ERR_INVALID_PARAMS, RpcContext
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)

METHOD = "runtime.work.running.scoped"
WORKSPACES = {"inst-a": "ws-a", "inst-a2": "ws-a", "inst-b": "ws-b"}


def _call(params: dict | None = None, context: RpcContext | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "rw", "method": METHOD, "params": params or {}},
                                    context=context)


def _chat(instance: str, session: str) -> None:
    with closing(chat_store()) as db:
        stored_chat(db, session, "agent", persona_instance_id=instance)


def _turn(owner, instance: str, session: str, turn: str) -> None:
    _chat(instance, session)
    owner.start(session, submission_id=turn)


@pytest.fixture
def home(tmp_path, monkeypatch, isolate_agent_runtime_root, recorded_owner):  # noqa: F811
    head = tmp_path / "home"
    head.mkdir()
    for module in (lanes_chat_turn, lanes_delegation, lanes_dispatch, lanes_process, ownership):
        if hasattr(module, "_head_home"):
            monkeypatch.setattr(module, "_head_home", lambda: (head, "test_home"))
    monkeypatch.setattr(RowContext, "_read_workspace", lambda self, handle: (WORKSPACES.get(handle), None))
    return recorded_owner


@pytest.fixture
def turns(home):
    _turn(home, "inst-a", "chat-a", "turn-a-running")
    _turn(home, "inst-a", "chat-a-old", "turn-a-ended")
    home.end("chat-a-old")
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


def test_a_row_is_lean(turns):
    [row] = _call({"session_id": "chat-a"})["result"]["rows"]
    for heavy in ("command", "tail_preview", "progress", "pid", "plan", "goal", "asked_by", "source_lane"):
        assert heavy not in row, heavy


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


def test_a_poll_with_the_last_revision_answers_unchanged_until_a_turn_ends(turns, home):
    first = _call({"workspace_id": "ws-b"})["result"]
    quiet = _call({"workspace_id": "ws-b", "since_revision": first["revision"]})["result"]
    assert quiet["unchanged"] is True and "rows" not in quiet and quiet["revision"] == first["revision"]
    home.end("chat-b")
    moved = _call({"workspace_id": "ws-b", "since_revision": first["revision"]})["result"]
    assert "unchanged" not in moved and moved["rows"][0]["status"] == "completed"
    assert moved["revision"] != first["revision"]


#: Another program that has the chat's store open; at a word it ends the running turn, as the session owner would.
_ENDS_THE_TURN = """
import sqlite3, sys, time
conn = sqlite3.connect(sys.argv[1])
conn.execute("SELECT COUNT(*) FROM messages").fetchone()
print("open", flush=True)
sys.stdin.readline()
with conn:
    conn.execute("INSERT INTO messages (session_id, role, content, timestamp) VALUES (?, 'assistant', 'done', ?)",
                 (sys.argv[2], time.time()))
    conn.execute("UPDATE session_admissions SET status='terminal', outcome='completed' WHERE target_session_id=?",
                 (sys.argv[2],))
print("ended", flush=True)
sys.stdin.readline()
"""


def _untouched_for_an_hour(*homes) -> None:
    """The stores' files read as written long ago, as those of agents nobody talks to do."""
    for home in homes:
        for file in home.glob("state.db*"):
            os.utime(file, (time.time() - 3600,) * 2)


def _store_home():
    from agent_runtime.chats import chat_session_db_path

    return chat_session_db_path().parent


@pytest.mark.skipif(sys.platform == "win32", reason="every ask reads the stores there")
def test_a_reply_that_ends_between_two_asks_shows_at_the_next_and_leaves_after_its_half_hour(turns, home, monkeypatch):
    """Another process writes it, into the store's ``-wal`` file alone. KILLING MUTATIONS, in ``owner_running``:
    ``_ended_of`` not comparing the files, or ``_store_as_written`` naming only ``state.db`` -> the reply never shows ended;
    ``_ended_of`` answering every kept turn -> it stays after its half hour."""
    from agent_runtime.running_work.running import ended

    agent, store = {"persona_instance_id": "inst-b"}, _store_home() / "state.db"
    writer = subprocess.Popen([sys.executable, "-I", "-c", _ENDS_THE_TURN, str(store), "chat-b"], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert writer.stdout.readline() == "open\n"
        _untouched_for_an_hour(store.parent)
        assert [row["status"] for row in _call(agent)["result"]["rows"]] == ["running"]
        before = store.stat().st_mtime_ns
        writer.stdin.write("\n")
        writer.stdin.flush()
        assert writer.stdout.readline() == "ended\n" and store.stat().st_mtime_ns == before
        home._running.pop("chat-b")
        os.utime(store.with_name("state.db-wal"), (time.time() - 60,) * 2)  # asked a minute later

        assert [row["status"] for row in _call(agent)["result"]["rows"]] == ["completed"]

        _untouched_for_an_hour(store.parent)
        assert _ids(_call(agent)) == _ids(_call(agent)) == ["chat_turn:turn-b-running"]
        monkeypatch.setattr(ended, "ENDED_RETENTION_SECONDS", -60)
        assert _call(agent)["result"]["rows"] == []
    finally:
        writer.communicate("\n", timeout=10)


def test_a_deleted_or_damaged_store_takes_its_ended_replies_with_it(home):
    """KILLING MUTATION: ``owner_running._ended_of`` not comparing the files -> the damaged store's reply stays listed."""
    from hermes_cli.profiles import create_profile, get_profile_dir

    homes = {}
    for name in ("gone", "damaged"):
        create_profile(name, no_alias=True, no_skills=True)
        homes[name] = get_profile_dir(name)
        with closing(chat_store(homes[name])) as db:
            stored_chat(db, f"chat-{name}", name, persona_instance_id="inst-a")
        home.start(f"chat-{name}", homes[name], submission_id=f"turn-{name}")
        home.end(f"chat-{name}")
    _untouched_for_an_hour(*homes.values())
    ask = {"workspace_id": "ws-a"}
    assert _ids(_call(ask)) == _ids(_call(ask)) == ["chat_turn:turn-damaged", "chat_turn:turn-gone"]

    shutil.rmtree(homes["gone"])
    for file in homes["damaged"].glob("state.db*"):
        file.unlink()
    (homes["damaged"] / "state.db").write_bytes(b"no database" * 200)
    os.utime(homes["damaged"] / "state.db", (time.time() - 3600,) * 2)
    assert _ids(_call(ask)) == _ids(_call(ask)) == []


def test_two_accounts_ask_in_turn_and_each_reads_its_own_ended_replies(home, monkeypatch):
    """KILLING MUTATION: ``build_running_work`` not asking ``sees`` -> each account reads the other's reply."""
    from agent_runtime.serve_methods.serve_rpc import caller_scope
    from tests.agent_runtime.test_paired_account_writes import DEVICE_IDENTITY, _paired

    monkeypatch.setattr(caller_scope, "device_identity", DEVICE_IDENTITY)
    readers = {}
    for name in ("one", "two"):
        account = {"one": "a", "two": "b"}[name] * 64
        readers[name] = _paired(account, device=f"phone-{name}", introduced=False)
        with closing(chat_store()) as db:
            stored_chat(db, f"chat-{name}", "agent", persona_instance_id="inst-a", client_scope=account)
        home.start(f"chat-{name}", submission_id=f"turn-{name}")
        home.end(f"chat-{name}")
    _untouched_for_an_hour(_store_home())

    for name, other in (("one", "two"), ("two", "one"), ("one", "two")):
        for ask in ({"persona_instance_id": "inst-a"}, {"workspace_id": "ws-a"}, {"session_id": f"chat-{name}"}):
            assert _ids(_call(ask, readers[name])) == [f"chat_turn:turn-{name}"]
        hidden = _call({"session_id": f"chat-{other}"}, readers[name])["result"]
        assert hidden["rows"] == [] and hidden["counts"]["total"] == 0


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

    The target turn is the owner's for that request, so its ``parent_work_id`` is the projection's own link; the
    request row and the tool call are lane rows.
    chat-b's own turn is unrelated work."""

    _turn(home, "inst-a", "chat-a", "turn-a-running")
    _chat("inst-b", "chat-b-for-a")
    target = home.start_request("req-1", sender_root="chat-a", session_id="chat-b-for-a")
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


def test_a_scheduled_runs_turn_names_the_run_beside_it(home, monkeypatch):
    """One run, two rows, and the turn's names the other as its reader sees it, or nothing where that one is not answered.
    Mutations, each red: link in ``link_turns_to_their_runs`` without asking ``runs``; use the run's own id there; answer
    the rows as they are in ``without_absent_runs``."""

    _chat("inst-a", "chat-a")
    home.start("chat-a", submission_id="sched:daily@1")
    _turn(home, "inst-b", "chat-b", "turn-b-running")
    monkeypatch.setattr(lanes_schedule, "scheduled_sends", lambda: [SentMessage(
        "chat-a", "sched:daily@1", "daily", {"schedule": "daily"}, "2026-12-23T10:00:00+00:00", False)])

    def told(**asked):
        rows = asked.pop("answer", running_work_in_scope)(**asked)
        rows = rows.get("rows") or rows["items"]
        assert not any("sent_as" in row for row in rows)
        return {(row["kind"], row["owner"]["session_id"]): (row["work_id"], row.get("parent_work_id")) for row in rows}

    def unnamed(row):
        return row if row["kind"] != "scheduled_turn" else unnamed_scheduled_run(row)

    for answer in (running_work_in_scope, surface.running_work_listing):
        rows = told(answer=answer)
        assert rows["scheduled_turn", "chat-a"][0] == "scheduled_turn:chat-a/sched:daily@1"
        assert rows["chat_turn", "chat-a"][1] == rows["scheduled_turn", "chat-a"][0]
        assert rows["chat_turn", "chat-b"][1] is None
        assert told(answer=answer, kind="chat_turn")["chat_turn", "chat-a"][1] is None
        seen = told(answer=answer, sees=unnamed)
        assert seen["chat_turn", "chat-a"][1] == seen["scheduled_turn", "chat-a"][0] and "daily" not in str(seen)
        assert told(answer=answer, sees=lambda row: row["kind"] == "chat_turn" and row)["chat_turn", "chat-a"][1] is None


def test_a_cycle_of_parents_answers_each_row_once(home, monkeypatch):
    def looped(*, now, accountant):
        return [work_row(kind="tool_call", stable_id=name, label=name, status="running", source_lane="live",
                         session_id=owner, extra={"parent_work_id": f"tool_call:{parent}"})
                for name, owner, parent in (("x", "chat-a", "y"), ("y", "", "x"), ("z", "", "z"))], _source("ok")

    monkeypatch.setattr(surface, "_COLLECTORS", (("tool_call", looped, True),))
    assert _ids(_call({"session_id": "chat-a"})) == ["tool_call:x", "tool_call:y"]
