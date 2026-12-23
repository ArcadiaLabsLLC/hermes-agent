"""A board whose rows run on the session owner (``board``: the board, the model, the owner's process and how to start
another), and what a test does to a claim on its way there. The owner is a process of its own, dialled as the serve does.
"""

from __future__ import annotations

import pytest

from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.one_owner import world  # noqa: F401  (the fixture)
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER
from tests.agent_runtime.test_authority_client import _answered
from tests.agent_runtime.test_owner_running_calls import CANCEL, SCOPED, _Desk, _until
from tests.agent_runtime.test_work_service import call, rows_of, start, work  # noqa: F401 (the fixture)


class _Board:
    """The board and the running-now list, as this computer's console or as a paired device of an account."""

    ask = _Desk.ask

    def __init__(self, home, work, number):  # noqa: F811
        from agent_runtime.agents import PersonaInstanceStore
        from agent_runtime.turn_requests import AuthorityClient
        from agent_runtime.chat_binding import bind_chat
        from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_DEVICE, TIER_CONSOLE, RpcCaller
        from agent_runtime.work import PersonaTurnExecutor
        from tests.agent_runtime.persona_instance_mint import mint_placed_instance
        from tests.agent_runtime.test_device_chat_link import _pair

        self.client, self.home, self.work = AuthorityClient(), home, work
        self.agent = mint_placed_instance("neko", placement=f"agent_{number}", workspace_id=work.ws).id
        self.root = _answered(lambda: self.client.create_chat(home, self.agent, title="Neko", request_id=f"home-{number}",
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
def board(monkeypatch, world, request):  # noqa: F811
    """The file's tests share the owner's process; each has a workspace, an agent and a chat of its own, and ends with
    nothing running there."""
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    first = world.enter(monkeypatch)
    work = request.getfixturevalue("work")
    start(work)
    if first:
        world.start()
    config = (world.home / "config.yaml").read_text(encoding="utf-8")
    board = _Board(world.home, work, world.tests)
    yield board, world.model, world.owner, world.start
    (world.home / "config.yaml").write_text(config, encoding="utf-8")
    for run in board.runs()[0]:
        board.ask(CANCEL, work_id=run)  # refused when it ended just now
    _until(lambda: _passes(monkeypatch)(late=True) or not _notes())


def _notes():
    from agent_runtime.turn_requests.run_record import run_record_path

    return list(run_record_path("").parent.glob("*.run"))


def _lose(monkeypatch, error, *, arrives):
    """The owner's answer to the next submits is lost: ``arrives`` says whether it had the message."""
    from agent_runtime.turn_requests import AuthorityClient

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
    from agent_runtime.turn_requests import run_record
    from agent_runtime.serve_process.owed_pass import _pass

    def settle(*, late=False):
        with monkeypatch.context() as time_goes_by:
            time_goes_by.setattr(run_record, "_AGAIN_S", 0.0)
            if late:
                time_goes_by.setattr(run_record, "_SENDING_S", -1.0)
            # MUTATION: leave settle_runs out of the pass and test_a_row_whose_start_is_not_known is taken for good.
            _pass(lambda call, *args, **kwargs: call(*args, **kwargs))

    return settle


def _refused(call):
    from agent_runtime.work import WorkRefused

    with pytest.raises(WorkRefused) as refusal:
        call()
    return refusal.value.reason.value
