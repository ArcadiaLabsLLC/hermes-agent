"""Work Board RPC contracts at the Work facade, against real disposable git boards."""
from tests.serve_authority import minted
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import subprocess

import pytest

from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.work import Reason, WorkRefused, default_brain_dir, work_request
from tests.agent_runtime.test_work_service import work, call, start, rows_of
from tests.agent_runtime.test_work_observation_read import _workspace


def test_concurrent_personal_ensure_makes_one_board():
    _workspace()
    caps = work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    owner = next(row["owner"] for row in caps["owners"] if row["kind"] == "personal")
    assert caps["personal_board"] == {"state": "missing"}
    assert not default_brain_dir("personal").exists()
    barrier = Barrier(2)

    def ensure(key):
        barrier.wait(timeout=10)
        return work_request("create_brain", {"kind": "personal", "install_id": caps["install_id"],
                                             "owner": owner, "request_id": key}, minted("runtime.work.create_brain", caller=STDIO_OWNER))

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(ensure, ("first", "second")))
    # MUTATION: return created=True for a live binding.
    assert sorted(row["created"] for row in results) == [False, True]
    assert results[0]["board"] == results[1]["board"]
    assert results[0]["board"]["slot"] == "brain"
    assert work_request("capabilities", {"observe": True}, minted("runtime.work.capabilities", caller=STDIO_OWNER))["personal_board"]["state"] == "present"


def _tip(work):
    return subprocess.check_output(["git", "-C", str(default_brain_dir(work.ws)), "rev-parse", "HEAD"],
                                   text=True).strip()


def test_reviewed_task_drop_rejects_changed_children_and_commits_once(work):
    parent = start(work, title="Check results")["task"]
    one = start(work, "child-1", title="One", group="check-results")["task"]
    two = start(work, "child-2", title="Two", group="check-results")["task"]

    def review():
        row = next(r for r in rows_of(call(work, "list")) if r["id"] == parent["id"])
        facts = row["board"]
        drop = next(d for d in facts["drops"] if d["column"] == "needs_you")
        assert drop["target_count"] == 2
        assert facts["progress"]["total"] == 2
        return {"note": row["note"], "task_id": row["id"], "slot": row["slot"], "guard": facts["guard"],
                "revision": row["revision"], "drop_id": drop["drop_id"], "question": "Ship today?"}

    old = review()
    call(work, "edit", request_id="changed", task_id=one["id"], note=one["note"], slot=one["slot"],
         title="Revised", body="Check again", expected_raw=one["raw"])
    # Hold the old child review against a current parent revision, even across a Git timestamp tick.
    old["revision"] = review()["revision"]
    before = _tip(work)
    with pytest.raises(WorkRefused) as stale:
        call(work, "move", request_id="old", **old)
    assert stale.value.reason is Reason.ROW_CHANGED
    assert _tip(work) == before
    fresh = review()
    moved = call(work, "move", request_id="fresh", **fresh)
    assert {ref["task_id"] for ref in moved["affected"]} == {one["id"], two["id"]}
    assert subprocess.check_output(["git", "-C", str(default_brain_dir(work.ws)), "rev-parse", "HEAD^"],
                                   text=True).strip() == before
    states = {r["id"]: r["status"] for r in rows_of(call(work, "list"))}
    assert states == {parent["id"]: "READY", one["id"]: "DECISION", two["id"]: "DECISION"}
    repeated = call(work, "move", request_id="fresh", **fresh)
    assert repeated["receipt"]["replayed"] and repeated["affected"] == moved["affected"]
    with pytest.raises(WorkRefused) as conflict:
        call(work, "move", request_id="fresh", **{**fresh, "question": "Other?"})
    assert conflict.value.reason is Reason.CONFLICT


def test_history_read_only_and_sync_evidence(work):
    task = start(work)["task"]
    listed = call(work, "list")
    assert listed["boards"][0]["sync"]["comparison"] == "equal"
    assert rows_of(listed)[0]["board"]["offers"]["release"]["reason"] == "not_claimant"
    where = {"slot": "brain", "task_id": task["id"]}
    ending = call(work, "close", request_id="archive", line=task["raw"], **where)["ending"]
    month = ending["date"][:7]
    history = call(work, "list", history_month=month)
    assert history["history"]["months"] == [month]
    card, = rows_of(history)
    assert card["board"]["column"] == "closed_by_owner"
    assert card["board"]["offers"]["edit"]["reason"] == "row_archived"
    assert call(work, "inspect", history_month=month, **where)["ending"]["outcome"] == "CLOSED"
    assert not rows_of(call(work, "list", history_month="2000-01"))


def test_rejected_second_edit_resets_the_first_before_readers_return(work, monkeypatch):
    """MUTATION: omit the reset in Writer._apply after the second child refuses."""
    from agent_runtime.work import Writer

    parent = start(work, "parent")["task"]
    for key in ("child-one", "child-two"):
        start(work, key, group="review", title=key)
    card = next(r for r in rows_of(call(work, "list")) if r["id"] == parent["id"])
    target = next(d for d in card["board"]["drops"] if d["column"] == "needs_you")
    original = Writer._edit
    writes = []

    def refuse_second(writer, op):
        if writes:
            raise WorkRefused(Reason.GRAMMAR_INVALID)
        writes.append(op.ref)
        return original(writer, op)

    monkeypatch.setattr(Writer, "_edit", refuse_second)
    before = _tip(work)
    with pytest.raises(WorkRefused) as refused:
        call(work, "move", request_id="rollback", slot=card["slot"], note=card["note"], task_id=card["id"],
             revision=card["revision"], guard=card["board"]["guard"], drop_id=target["drop_id"], question="Ship?")
    assert refused.value.reason == Reason.GRAMMAR_INVALID and writes
    assert _tip(work) == before
    assert [row["status"] for row in rows_of(call(work, "list", observe=True))] == ["READY"] * 3


def test_reviewed_close_is_replayable_and_archive_failure_is_incomplete(work, monkeypatch):
    """An unreadable archive must not turn into a verified empty month."""
    from agent_runtime.work.boards.work_store import board

    start(work)
    row, = rows_of(call(work, "list"))
    args = dict(request_id="close-one", slot=row["slot"], task_id=row["id"], note=row["note"],
                guard=row["board"]["guard"], line=row["raw"])
    with pytest.raises(WorkRefused) as swapped:
        call(work, "close", client_scope="b" * 64, **args)
    assert swapped.value.reason is Reason.ROW_CHANGED
    closed = call(work, "close", **args)
    replay = call(work, "close", **args)
    assert replay["receipt"]["replayed"] and replay["affected"] == closed["affected"] == [row["board"]["ref"]]
    month = closed["ending"]["date"][:7]
    with pytest.raises(WorkRefused) as archived:
        call(work, "close", history_month=month, **args)
    assert archived.value.reason is Reason.ROW_ARCHIVED

    def unavailable(_):
        raise OSError("private path")

    monkeypatch.setattr(board, "archive_notes", unavailable)
    listed = call(work, "list", history_month=month)
    assert not listed["history"]["complete"] and not listed["counts"]["complete"]
    assert listed["boards"][0]["refused"]["reason"] == "work_unavailable"


def test_live_attempt_requires_exact_session_message_and_workspace(work, monkeypatch):
    """MUTATION: join on message alone or return the task ID for Stop."""
    from types import SimpleNamespace
    from agent_runtime import running_work, chat_turn
    from agent_runtime.work import RowRef
    from agent_runtime.work.boards import run_targets

    task = start(work)["task"]
    ref = RowRef(task["slot"], task["note"], task["id"])
    record = SimpleNamespace(workspace_id=work.ws, ref=ref, run_id="root/message", state=run_targets.RecordState.RUNNING)
    monkeypatch.setattr(run_targets, "records", lambda: [record])
    turn = dict(root_chat_session_id="other", client_message_id="message", turn_id="turn")
    monkeypatch.setattr(chat_turn, "all_mission_chat_turn_records", lambda: [turn])
    live = dict(workspace_id=work.ws, work_id="chat_turn:turn", cancellable=True)
    monkeypatch.setattr(running_work, "running_work_in_scope", lambda **kwargs: {"rows": [live]})

    def facts():
        return rows_of(call(work, "list"))[0]["board"]

    assert not facts()["runs"]
    turn["root_chat_session_id"] = "root"
    active = facts()
    assert active["runs"][0]["work_id"] == "chat_turn:turn"
    assert active["offers"]["stop"]["offered"]
    assert active["offers"]["run_again"]["reason"] == "restart_unsupported"
    live["workspace_id"] = "other"
    assert not facts()["offers"]["stop"]["offered"]


def test_content_can_differ_at_equal_commit(work):
    """MUTATION: infer queue equality from Git heads alone."""
    row = start(work)["task"]
    path = default_brain_dir(work.ws) / row["note"]
    path.write_text(path.read_text(encoding="utf8") + "\nA checkout-only change.\n", encoding="utf8")
    sync = call(work, "list", observe=True)["boards"][0]["sync"]
    assert sync["comparison"] == "different" and sync["dirty"]
    assert sync["checkout_head"] == sync["work_head"] == _tip(work)
