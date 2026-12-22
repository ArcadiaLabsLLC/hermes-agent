"""A claimed row's run on the session owner, as the board and the running-now list show it: its Cancel, what is left
of it afterwards, and an owner that dies and comes back. The owner is a process of its own, dialled as the serve does."""

from __future__ import annotations

import pytest

from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, _reason
from tests.agent_runtime.test_authority_client import WORK, _answered, _wait, start_owner  # noqa: F401 (the fixture)
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 (the fixture)
from tests.agent_runtime.test_owner_running_calls import CANCEL, SCOPED, _Desk, _until
from tests.agent_runtime.test_work_service import call, rows_of, start, work  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(480)  # a gateway process started twice


class _Board:
    """The board and the running-now list, as this computer's console or as a paired device of an account."""

    ask = _Desk.ask

    def __init__(self, home, work):  # noqa: F811
        from agent_runtime.agents import PersonaInstanceStore
        from agent_runtime.chat_turn import AuthorityClient
        from agent_runtime.chats import bind_chat
        from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_DEVICE, TIER_CONSOLE, RpcCaller
        from agent_runtime.work import PersonaTurnExecutor
        from tests.agent_runtime.persona_instance_mint import mint_placed_instance
        from tests.agent_runtime.test_device_chat_link import _pair

        self.client, self.home, self.work = AuthorityClient(), home, work
        self.agent = mint_placed_instance("neko", workspace_id=work.ws).id
        self.root = _answered(lambda: self.client.create_chat(home, self.agent, title="Neko", request_id="home",
                                                              client_scope=MINE))
        bind_chat(PersonaInstanceStore(), persona_id="neko", session_id=self.root, persona_instance_id=self.agent)
        work.executor = PersonaTurnExecutor()
        self.mine, self.other = (
            RpcCaller(kind=CALLER_DEVICE, device_id=_pair(scope).device_id, device_tier=TIER_CONSOLE,
                      device_kind=DEVICE_KIND_DEVICE, transport="gateway") for scope in (MINE, OTHER))

    def row(self, caller=LOCAL_CONSOLE):
        scope = {key: value for key, value in self.work.scope.items() if key != "client_scope"}
        [row] = rows_of(self.ask("runtime.work.list", caller, **scope)["result"])
        return row

    def runs(self, caller=LOCAL_CONSOLE):
        board = self.row(caller)["board"]
        return [run["work_id"] for run in board["runs"] if run["cancel"]["offered"]], board["offers"]["stop"]["offered"]

    def claim(self, request_id, **how):
        row = self.row()
        return _answered(lambda: call(self.work, "claim", request_id=request_id, slot=row["slot"], task_id=row["id"],
                                      who=f"persona:{self.agent}", **how))

    def rename(self, title):
        row = self.row()
        call(self.work, "edit", request_id=title, slot=row["slot"], note=row["note"], task_id=row["id"], title=title,
             body="Do it.", expected_raw=row["raw"])

    def release(self, request_id):
        call(self.work, "release", request_id=request_id, status="READY 2026-12-22", slot="brain", task_id=self.row()["id"])

    def cancel(self):
        ([run], _offered) = _until(lambda: (found := self.runs())[0] and found)
        assert self.ask(CANCEL, work_id=run)["result"]["status"] == "cancelled"

    def ended(self, caller=LOCAL_CONSOLE):
        rows = self.ask(SCOPED, caller, session_id=self.root)["result"]["rows"]
        return [row["outcome"] for row in rows if row["kind"] == "chat_turn" and row.get("finished_at")]


@pytest.fixture
def board(monkeypatch, start_owner, persona_turns, work):  # noqa: F811
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    start(work)
    owner = start_owner()
    return _Board(persona_turns[0].home, work), persona_turns[1], owner, start_owner


def test_a_running_work_row_is_cancelled_from_the_board_and_stays_cancelled(board):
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


def test_a_run_that_keeps_going_is_cancelled_whole_and_a_dead_owners_is_not_running(board):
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


def _lose(monkeypatch, error, *, arrives):
    """The owner's answer to the next submits is lost: ``arrives`` says whether it had the message."""
    from agent_runtime.chat_turn import AuthorityClient

    submit = AuthorityClient.submit

    def lost(self, *args, **kwargs):
        if arrives:
            _answered(lambda: submit(self, *args, **kwargs))
        raise error

    patch = monkeypatch.context()
    patch.__enter__().setattr(AuthorityClient, "submit", lost)
    return patch


def _passes(monkeypatch):
    """The serve's pass over what its runs left, as if ``late`` seconds had gone by."""
    from types import SimpleNamespace

    from agent_runtime.chat_turn.engine import run_record
    from agent_runtime.serve_process.queued_turns import queued_turn_runner_policy

    policy = queued_turn_runner_policy(SimpleNamespace())

    def settle(*, late=False):
        with monkeypatch.context() as time_goes_by:
            time_goes_by.setattr(run_record, "_AGAIN_S", 0.0)
            if late:
                time_goes_by.setattr(run_record, "_SENDING_S", -1.0)
            # MUTATION: leave settle_runs out of the pass and test_a_row_whose_start_is_not_known is taken for good.
            policy.on_owner(lambda call, *args, **kwargs: call(*args, **kwargs))

    return settle


def _refused(call):
    from agent_runtime.work import WorkRefused

    with pytest.raises(WorkRefused) as refusal:
        call()
    return refusal.value.reason.value


def test_a_row_whose_start_is_not_known_stays_taken_until_it_is(board, monkeypatch):
    from agent_runtime.chat_turn.engine import run_record
    from agent_runtime.chat_turn.engine.run_record import run_record_path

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


def test_a_run_no_owner_could_take_leaves_no_goal(board, monkeypatch):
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


def test_a_fire_whose_answer_is_lost_is_that_run_when_it_is_sent_again(board, monkeypatch):
    """A schedule holds such a fire and sends it again under the same name."""
    from functools import partial

    from agent_runtime.work import GoalMode, RowRef, engine_hooks, fire_row

    board, model, _owner, _start_owner = board  # noqa: F811
    row = board.row()
    fire = partial(fire_row, board.work.executor, RowRef(row["slot"], row["note"], row["id"]), board.agent, "daily:1",
                   GoalMode.NONE, {"schedule": "daily"}, **engine_hooks())
    model.script = [{"sleep": 60, "text": "late"}]
    lost = _lose(monkeypatch, TimeoutError("no answer"), arrives=False)
    assert [_refused(fire), _refused(fire)] == ["work_outcome_unknown"] * 2  # it may still arrive
    lost.__exit__(None, None, None)
    _passes(monkeypatch)(late=True)
    assert not board.row()["taken"]
    model.script = [{"sleep": 8, "text": "did it"}]
    lost = _lose(monkeypatch, TimeoutError("no answer"), arrives=True)
    assert _refused(fire) == "work_outcome_unknown"
    lost.__exit__(None, None, None)
    _until(lambda: model.requests)
    assert fire().run_id.startswith(board.root)
    assert board.row()["taken"]["persona_instance_id"] == board.agent

    # Sent again once that run is over and its agent gave the row back: nothing runs, and nobody holds the row.
    _until(lambda: board.ended() and not board.runs()[1])
    board.release("r1")
    assert fire().run_id.startswith(board.root)
    assert not board.row()["taken"]
    assert len(model.requests) == 1


def test_a_row_lent_the_agents_own_skills_runs_with_them_and_another_is_refused_by_name(board, tmp_path):
    """What the app's picker offers for a row is the agent's: its own folder (a category's too), the shared one and
    the ones its config adds. A skill of the install's own profile is none of them."""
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
        (folder / name).mkdir(parents=True)
        (folder / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: d\n---\nBODY-{name}\n", encoding="utf-8")
    offered = ["own", "cat/sorted", "shared", "outside"]
    with process_home_scope(board.home):
        listed = {row["id"] for row in skill_inspection_reader().catalog(can_load=True)}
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
