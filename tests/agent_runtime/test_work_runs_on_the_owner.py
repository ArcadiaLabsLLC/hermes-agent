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

pytestmark = pytest.mark.timeout(300)  # a gateway process started twice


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
