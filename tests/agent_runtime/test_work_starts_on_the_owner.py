"""A claimed row whose run may not have reached the session owner: nobody else gets the row until that is known, and a
run that never was leaves nothing behind. What the board shows of a run there: ``test_work_runs_on_the_owner``."""

from __future__ import annotations

import threading

import pytest

from tests.agent_runtime.one_owner import world  # noqa: F401  (the fixture)
from tests.agent_runtime.test_authority_chat_verbs import MINE
from tests.agent_runtime.test_authority_client import WORK, _answered, _wait
from tests.agent_runtime.test_owner_running_calls import _until
from tests.agent_runtime.test_work_service import work  # noqa: F401 (the fixture)
from tests.agent_runtime.work_on_the_owner import _lose, _passes, _refused, board  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(180)  # a gateway process started twice


def test_a_row_whose_start_is_not_known_stays_taken_until_it_is(board, monkeypatch):  # noqa: F811
    from agent_runtime.turn_requests import run_record
    from agent_runtime.turn_requests.run_record import run_record_path

    board, model, owner, start_owner = board  # noqa: F811
    settle = _passes(monkeypatch)

    # The answer was lost, the run was not: nobody else gets the row.
    model.script = [{"sleep": 60, "text": "late"}]
    lost = _lose(monkeypatch, TimeoutError("no answer"), arrives=True)
    assert _refused(lambda: board.claim("c1")) == "work_outcome_unknown"
    lost.__exit__(None, None, None)
    _until(lambda: model.requests)
    settle(late=True)
    assert board.row()["taken"]["persona_instance_id"] == board.agent
    assert _refused(lambda: board.claim("c2")) == "already_taken"
    board.cancel()  # it is on the board as any run
    _until(lambda: board.ended() == ["stopped"])  # Cancel answers before the turn is over, and its note stays until then

    # It never arrived: the row is held while it still may, over a serve's or an owner's death, then free again.
    board.release("r1")
    asked = len(model.requests)
    lost = _lose(monkeypatch, TimeoutError("no answer"), arrives=False)
    assert _refused(lambda: board.claim("c3", goal_mode="until_done")) == "work_outcome_unknown"
    lost.__exit__(None, None, None)
    [note] = run_record_path("").parent.glob("*.run")
    import json

    late = json.loads(note.read_text(encoding="utf-8"))["submission_id"]
    settle()
    assert board.row()["taken"]["persona_instance_id"] == board.agent
    owner.kill()
    owner.wait()
    with monkeypatch.context() as time_goes_by:  # looked at by a list, which must not forget it
        time_goes_by.setattr(run_record, "_SENDING_S", -1.0)
        assert board.runs()[1] is False
    settle(late=True)
    assert not board.row()["taken"]  # with its owner dead, and nobody asked
    start_owner()
    _until(lambda: settle(late=True) or not list(run_record_path("").parent.iterdir()))

    # Should the message come after all, it runs nothing: the row may be somebody else's by now.
    from gateway.owner_identity import host_owner_subject

    sent = _answered(lambda: board.client.submit(board.home, board.root, "late", subject=host_owner_subject(),
                                                 submission_id=late, turn_author=WORK))
    assert _wait(board.client, board.home, board.root, sent["admission_id"], "terminal")["outcome"] == "failed"
    assert len(model.requests) == asked
    model.script = [{"sleep": 60, "text": "late"}]
    board.claim("c4", goal_mode="until_done")  # no goal of the run that never was is in the way
    _until(lambda: len(model.requests) == asked + 1)


def test_a_run_no_owner_could_take_leaves_no_goal(board, monkeypatch):  # noqa: F811
    from hermes_cli.gateway_client import GatewayUnavailableError

    board, model, _owner, _start_owner = board  # noqa: F811
    settle = _passes(monkeypatch)
    lost = _lose(monkeypatch, GatewayUnavailableError("gone", "absent"), arrives=False)
    assert _refused(lambda: board.claim("c1", goal_mode="until_done")) == "work_unavailable"
    lost.__exit__(None, None, None)
    assert not board.row()["taken"]

    # The person's next message in the chat is only that, and another task can keep going there.
    from gateway.owner_identity import host_owner_subject

    settle()
    model.script = [{"text": "hello"}, {"sleep": 60, "text": "late"}]
    sent = _answered(lambda: board.client.submit(board.home, board.root, "hi", subject=host_owner_subject(),
                                                 submission_id="hi", turn_author=WORK))
    assert _wait(board.client, board.home, board.root, sent["admission_id"], "terminal")["outcome"] == "completed"
    assert len(model.requests) == 1
    board.rename("Another")
    lost = _lose(monkeypatch, GatewayUnavailableError("gone", "absent"), arrives=False)
    assert _refused(lambda: board.claim("c2", goal_mode="until_done")) == "work_unavailable"
    lost.__exit__(None, None, None)
    board.rename("Third")
    board.claim("c3", goal_mode="until_done")  # at once, before any pass
    _until(lambda: len(model.requests) == 2)


def test_a_fire_whose_answer_is_lost_is_that_run_when_it_is_sent_again(board, monkeypatch):  # noqa: F811
    """A schedule holds such a fire and sends it again under the same name."""
    from functools import partial

    from agent_runtime.work import GoalMode, RowRef, engine_hooks, fire_row

    from tests.agent_runtime.test_device_chat_link import _pair
    from tests.agent_runtime.test_paired_account_writes import ACCOUNT, _in_namespace

    board, model, _owner, _start_owner = board  # noqa: F811
    _in_namespace(monkeypatch, ACCOUNT)  # its chat names this computer's account, so the fires run there
    _pair(MINE, for_device_id="acctdev_phone")
    row = board.row()
    fire = partial(fire_row, board.work.executor, RowRef(row["slot"], row["note"], row["id"]), board.agent, "daily:1",
                   GoalMode.NONE, {"schedule": "daily"}, **engine_hooks())
    model.script = [{"sleep": 60, "text": "late"}]
    lost = _lose(monkeypatch, TimeoutError("no answer"), arrives=False)
    assert [_refused(fire), _refused(fire)] == ["work_outcome_unknown"] * 2  # it may still arrive
    lost.__exit__(None, None, None)
    _passes(monkeypatch)(late=True)
    assert not board.row()["taken"]
    release = threading.Event()
    model.script = [{"held": release, "text": "did it"}]
    lost = _lose(monkeypatch, TimeoutError("no answer"), arrives=True)
    assert _refused(fire) == "work_outcome_unknown"
    lost.__exit__(None, None, None)
    _until(lambda: model.requests)
    assert fire().run_id.startswith(board.root)
    assert board.row()["taken"]["persona_instance_id"] == board.agent
    release.set()

    # Sent again once that run is over and its agent gave the row back: nothing runs, and nobody holds the row.
    _until(lambda: board.ended() and not board.runs()[1])
    board.release("r1")
    assert fire().run_id.startswith(board.root)
    assert not board.row()["taken"]
    assert len(model.requests) == 1
