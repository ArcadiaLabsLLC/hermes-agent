"""One life of an account's processes, for ``test_moved_account``: ``python -m tests.agent_runtime.moved_account_life``
starts the session owner of the account at ``HERMES_HOME``, does what its argument says, and answers one JSON line.

A process of its own each time, as after every move: much of upstream reads its home once, when it is imported."""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime import turn_requests
from agent_runtime.work.boards.work_store import default_brain, engine
from agent_runtime.work.boards.work_store.board import board_rows, default_board
from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor
from tests.agent_runtime import session_owner as rig

ISSUED = "2026-12-23T10:00:00+00:00"


def _until(holds):
    until = time.monotonic() + 20
    while not holds():
        assert time.monotonic() < until, "it did not come about"
        time.sleep(0.05)


def _runs():
    return {run.origin["rows"][0][2]: run.phase for run in turn_requests.lent_runs(engine.WORKSPACE_ORIGIN_KEY)}


class Life:
    def __init__(self, home: Path):
        self.home, self.owner = home, rig._Authority(home)
        self.client = turn_requests.AuthorityClient(self.owner.held["runner"], self.owner.loop)
        turn_requests.AuthorityClient = lambda: self.client  # no socket to dial here

    def start(self, workspace, agent, row_id):
        """The board starts the row's work."""
        board = default_board(workspace)
        row = next(row for row in board_rows(board) if row.ref.id == row_id)
        engine.start_row_turn(PersonaTurnExecutor(), workspace, row, None, persona=agent)
        return str(board.checkout)

    def says(self, chat, text):
        return self.owner.turn(text, session_id=chat).outcome


def begin(base_url, project):
    """The account is made and used, and its owner dies while the board's first row runs and the second waits."""
    from agent_runtime.store import WorkspaceStore
    from tests.agent_runtime.persona_instance_mint import mint_instance

    home, _ = rig._neko(SimpleNamespace(base_url=base_url), "auxiliary:\n  vision:\n    provider: custom\n"
                        f"    base_url: {base_url}\n    api_key: aux\n")
    agent = mint_instance("neko").id
    workspace = WorkspaceStore().create(name="Garden").id
    default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    queue = default_board(workspace)
    (queue.checkout / queue.brain_dir / "q.md").write_text("---\ntype: queue\n---\n\n" + "".join(
        f"- **`RT-{n}` — water bed {n}** · READY 2026-12-23\n" for n in range(1, 5)), encoding="utf-8")
    life = Life(home)
    chat, *others = [life.client.create_chat(home, agent, title=f"chat {n}", request_id=f"chat-{n}") for n in range(4)]

    async def chat_in_project():
        rpc, _ = await life.owner.client()
        return (await rpc("session.create", request_id=uuid.uuid4().hex, cwd=project, source="gui"))["session_id"]

    abroad = life.owner.run(chat_in_project())
    assert life.says(chat, "write made0.txt") == "completed"
    life.start(workspace, agent, "RT-1")
    _until(lambda: _runs() == {"RT-1": "running"})
    life.start(workspace, agent, "RT-2")
    answer({"chat": chat, "others": others, "abroad": abroad, "workspace": workspace, "runs": _runs()})
    os._exit(0)


def go_on(made, row_id, told):
    """The same chats and the same board, wherever the account is now."""
    home = Path(os.environ["HERMES_HOME"]) / "profiles" / "neko"
    life = Life(home)
    _until(lambda: not _runs())
    said = {name: life.says(told[name], text) for name, text in (("chat", f"write {made}"), ("abroad", "where"))}
    refused = [life.says(other, "hello") for other in told["others"]]
    board = life.start(told["workspace"], "personainst_neko_agent_1", row_id)
    _until(lambda: not _runs())
    life.owner.close()
    answer({**said, "refused": refused, "board": board})


def answer(facts):
    print("LIFE " + json.dumps(facts), flush=True)


if __name__ == "__main__":
    rig._environment(pytest.MonkeyPatch(), Path(os.environ["HERMES_HOME"]), Path(os.environ["HERMES_HOME"]) / "agent-runtime")
    {"begin": begin, "go_on": go_on}[sys.argv[1]](*json.loads(sys.argv[2]))
    sys.stdout.flush()
    os._exit(0)
