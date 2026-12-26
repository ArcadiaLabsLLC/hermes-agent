"""A claimed row's run on the session owner, as the board and the running-now list show it: its Cancel, what is left
of it afterwards, an owner that dies and comes back, and the skills lent with it. A start that is lost or refused:
``test_work_starts_on_the_owner``."""

from __future__ import annotations

import threading

import pytest

from tests.agent_runtime.one_owner import world  # noqa: F401  (the fixture)
from tests.agent_runtime.test_authority_chat_verbs import _reason
from tests.agent_runtime.test_authority_client import WORK, _answered, _wait
from tests.agent_runtime.test_owner_running_calls import CANCEL, _until
from tests.agent_runtime.test_work_service import call, work  # noqa: F401 (the fixture)
from tests.agent_runtime.work_on_the_owner import board  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(150)  # a gateway process started twice


def test_a_running_work_row_is_cancelled_from_the_board_and_stays_cancelled(board):  # noqa: F811
    board, model, owner, start_owner = board  # noqa: F811
    model.script = [{"sleep": 60, "text": "late"}]
    board.claim("c1")
    _until(lambda: model.requests)
    ([run], offered) = _until(lambda: (found := board.runs())[0] and found)
    assert offered and board.runs(board.mine) == ([run], True)
    # Another account may read the board, never whose run it is.
    assert board.runs(board.other) == ([], False)
    assert _reason(board.ask(CANCEL, board.other, work_id=run)) == "not_found"

    assert board.ask(CANCEL, board.mine, work_id=run)["result"]["status"] == "cancelled"
    _until(lambda: board.ended() == ["stopped"])
    assert board.runs() == ([], False) and board.ended(board.other) == []
    assert board.row()["taken"]["persona_instance_id"] == board.agent  # the agent's still: releasing it is another act
    owner.kill()
    owner.wait()
    start_owner()
    assert (board.ended(), board.runs()) == (["stopped"], ([], False))

    # Nothing of the Stop is left on the chat: the row can be given to the agent again.
    asked = len(model.requests)
    model.script = [{"sleep": 60, "text": "late"}]
    board.release("r1")
    board.claim("c2")
    _until(lambda: len(model.requests) > asked)
    _until(lambda: board.runs()[1])


def test_a_run_that_keeps_going_is_cancelled_whole_and_a_dead_owners_is_not_running(board):  # noqa: F811
    board, model, owner, start_owner = board  # noqa: F811
    model.script = [{"text": "working on it"}, {"sleep": 60, "text": "late"}]
    board.claim("c1", goal_mode="until_done")
    _until(lambda: len(model.requests) == 2)  # its goal sent the next turn, which the owner names itself
    board.cancel()
    _until(lambda: "stopped" in board.ended())
    assert board.runs() == ([], False)

    # A later message of the person's is only that.
    model.script = [{"text": "hello"}]
    from gateway.owner_identity import host_owner_subject

    def says(text):
        return _answered(lambda: board.client.submit(board.home, board.root, text, subject=host_owner_subject(),
                                                     submission_id=text, turn_author=WORK))

    sent = says("hi")
    assert _wait(board.client, board.home, board.root, sent["admission_id"], "terminal")["outcome"] == "completed"
    asked = len(model.requests)
    model.script = [{"sleep": 60, "text": "late"}]
    board.release("r1")
    board.claim("c2", goal_mode="until_done")  # the goal is gone, or the chat would be busy with it
    _until(lambda: len(model.requests) == asked + 1)
    board.cancel()  # in its own turn, before any its goal sends
    model.script = [{"text": "working on it"}, {"sleep": 60, "text": "late"}]
    board.release("r2")
    board.claim("c3", goal_mode="until_done")
    _until(lambda: len(model.requests) == asked + 3)

    owner.kill()
    owner.wait()
    start_owner()
    _until(lambda: board.runs() == ([], False))
    assert board.row()["board"]["runs_complete"]  # nothing runs, and that is known
    assert len(model.requests) == asked + 3
    # Its goal went with it: the chat takes another run that keeps going.
    model.script = [{"sleep": 60, "text": "late"}]
    board.release("r3")
    board.claim("c4", goal_mode="until_done")
    _until(lambda: len(model.requests) == asked + 4)


def test_a_run_a_removed_device_told_to_keep_going_ends_with_its_round(board):  # noqa: F811
    from agent_runtime.chat_settings import chat_goal
    from agent_runtime.devices import peer_store_root, remove_device
    from agent_runtime.serve_methods import RpcContext, serve_rpc

    board, model, _owner, _start_owner = board  # noqa: F811
    answer = threading.Event()
    model.script = [{"held": answer, "text": "working on it"}, {"text": "working on"}]
    asked, row = len(model.requests), board.row()
    scope = {key: value for key, value in board.work.scope.items() if key != "client_scope"}
    claim = {**scope, "request_id": "d1", "slot": row["slot"], "task_id": row["id"], "who": f"persona:{board.agent}",
             "goal_mode": "until_done"}
    claimed = []
    serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.work.claim", "params": claim}, RpcContext(
        caller=board.mine, work_executor=lambda: board.work.executor,
        spawn_reply=lambda reply: claimed.append(reply()) or True))
    assert claimed[0]["result"]["goal_mode"] == "until_done"
    _until(lambda: len(model.requests) == asked + 1)
    assert remove_device(peer_store_root(), board.mine.device_id).devices == 1
    answer.set()
    _until(lambda: chat_goal.manager(board.root).state.status == "paused")
    assert len(model.requests) == asked + 1


def test_a_row_lent_the_agents_own_skills_runs_with_them_and_another_is_refused_by_name(board, tmp_path):  # noqa: F811
    """What the app's picker offers for a row is the agent's: its own folder (a category's too), the shared one and
    the ones its config adds. A skill of the install's own profile is none of them.
    MUTATION: leave ``loader_name`` out of the check, of the run's load or of the detail -> ``cat/sorted`` is refused."""
    from agent_runtime.install_roots import get_shared_skills_dir, process_home_scope
    from agent_runtime.skills import skill_inspection_reader
    from agent_runtime.work import WorkRefused

    board, model, _owner, _start_owner = board  # noqa: F811
    install = board.home.parent.parent
    with (board.home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write(f"  external_dirs: ['{tmp_path / 'elsewhere'}']\n")  # its last block is ``skills:``
    for folder, name in ((board.home / "skills", "own"), (board.home / "skills" / "cat", "sorted"),
                         (get_shared_skills_dir(), "shared"), (tmp_path / "elsewhere", "outside"),
                         (install / "skills", "installs")):
        package = folder / ("sorted-v2" if name == "sorted" else name)  # offered by its name, not by its folder's
        package.mkdir(parents=True)
        (package / "SKILL.md").write_text(f"---\nname: {name}\ndescription: d\n---\nBODY-{name}\n", encoding="utf-8")
    offered = ["own", "cat/sorted", "shared", "outside"]
    with process_home_scope(board.home):
        listed = {row["id"] for row in skill_inspection_reader().catalog(can_load=True)}
        assert "BODY-sorted" in skill_inspection_reader().detail("cat/sorted", can_load=True)["content"]
    assert {*offered} <= listed and "installs" not in listed

    def lend(request_id, *skills):
        row = board.row()
        return call(board.work, "lend_skills", request_id=request_id, slot=row["slot"], task_id=row["id"], skills=list(skills))

    with pytest.raises(WorkRefused) as refusal:
        lend("l1", "own", "installs")
    assert set(refusal.value.data["rejected_skills"]) == {"installs"} and not board.row()["skills"]
    assert "installs cannot be loaded" in str(refusal.value) and "add it to the agent's skills" in str(refusal.value)

    lend("l2", *offered)
    model.script = [{"text": "done"}]
    board.claim("c1")
    _until(lambda: model.requests)
    asked = str(model.requests[0]["messages"])
    assert [name for name in ("own", "sorted", "shared", "outside") if f"BODY-{name}" not in asked] == []
