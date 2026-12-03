"""The boards, the chat list, the operator channels and the identity map, each its own call.

Rows RT-PKG-ETERNIA-LISTS-BOARDS-WITH-ONE-CALL, RT-PKG-ETERNIA-LISTS-AN-AGENTS-CHATS-WITH-ONE-CALL and
RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL (owner 2026-12-03: "make sure we
are doing rpc too not reading from the big frame"). One fixture builds both the frame and the call, so
Eternia swaps its read source with no shape change; the domain reads never reach into
``agent_runtime.snapshot`` (plan ``hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

import pytest

from agent_runtime import serve_rpc
from agent_runtime.serde import to_jsonable
from tests.agent_runtime.test_frame_list_reads import ROOT, _imported_modules
from tests.agent_runtime.test_persona_instance_identity import _seed_row

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

DEV = "personainst_dev_agent_1"
QA = "personainst_qa_agent_1"


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


def _result(method: str, params: dict | None = None) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


def _frame() -> dict:
    from agent_runtime.snapshot import build_snapshot

    return to_jsonable(build_snapshot())


class _FakeSessionDB:
    def __init__(self, sessions):
        self.sessions = sessions

    def close(self):
        return None

    def list_sessions_rich(self, **kwargs):
        return list(self.sessions)

    def get_session(self, session_id):
        for session in self.sessions:
            if session.get("id") == session_id:
                return dict(session)
        return None

    def get_messages(self, session_id):
        return []


@pytest.fixture
def two_agents_chatting(monkeypatch):
    """Two agents, each with an open chat in one chat store the frame and the calls both read."""

    import agent_runtime.snapshot as snapshot_module
    from agent_runtime import chat_session_scope
    from agent_runtime.persona_assignments import PersonaInstanceStore

    db = _FakeSessionDB([
        {"id": "chat_dev_1", "title": "Dev chat", "preview": "api_key: sk-live-abcdefghijklmnop",
         "message_count": 2, "started_at": 100, "last_active": 300},
        {"id": "chat_qa_1", "title": "QA chat", "preview": "hello", "message_count": 1,
         "started_at": 110, "last_active": 200},
    ])
    monkeypatch.setattr(chat_session_scope, "open_chat_session_db", lambda scope=None, **_access: db)
    monkeypatch.setattr(snapshot_module.details, "_default_persona_session_db", lambda: db)
    store = PersonaInstanceStore()
    store.open_chat(persona_id="dev", persona_instance_id=DEV, session_id="chat_dev_1")
    store.open_chat(persona_id="qa", persona_instance_id=QA, session_id="chat_qa_1")
    return db


def test_the_board_list_answers_the_frames_boards():
    """KILLING MUTATION (lane w1127m-hmreads2, seen red): ``read_boards`` listing the workspaces without
    the archived ones -- the archived workspace's board reads ``orphaned`` on the call alone."""

    from agent_runtime import paths
    from agent_runtime.board_store import BoardStore
    from agent_runtime.store import WorkspaceStore

    workspaces = WorkspaceStore()
    live = workspaces.create(name="Live team")
    gone = workspaces.create(name="Gone team")
    boards = BoardStore()
    board = boards.ensure_default_board(live.id)
    boards.add_card(board_id=board.board_id, title="Rotate api_key: sk-live-abcdefghijklmnop")
    boards.add_card(board_id=board.board_id, title="Second card")
    boards.ensure_default_board(gone.id)
    workspaces.archive(gone.id)
    broken = paths.boards_root() / "board_broken"
    broken.mkdir(parents=True)
    (broken / "board.json").write_text("{not json", encoding="utf-8")

    frame = _frame()
    answer = _result("runtime.board.list")

    assert answer["boards"] == list(frame["boards"].values())
    assert answer["boards_unreadable"] == frame["boards_unreadable"] == 1
    by_workspace = {row["workspace_id"]: row for row in answer["boards"]}
    assert by_workspace[gone.id]["orphaned"] is False
    assert [card["title"] for card in by_workspace[live.id]["cards"]][0] == "Rotate api_key: [redacted]"


def test_the_chat_list_answers_the_frames_chat_rows(two_agents_chatting):
    frame = _frame()
    rows = _result("runtime.persona.chat.list")["persona_chat_history"]

    assert rows == frame["persona_chat_history"]
    assert {row["session_id"] for row in rows} == {"chat_dev_1", "chat_qa_1"}
    assert all(row["messages"] == [] and row["messages_evicted"] is True for row in rows)
    assert all("clarify_token" in row for row in rows)


def test_one_agents_chat_list_is_its_rows_of_the_frames_list(two_agents_chatting):
    """KILLING MUTATION (seen red): ``read_persona_chat_list`` returning every row for a named agent."""

    frame = _frame()
    rows = _result("runtime.persona.chat.list", {"persona_instance_id": DEV})["persona_chat_history"]

    assert rows == [row for row in frame["persona_chat_history"] if row["persona_instance_id"] == DEV]
    assert [row["session_id"] for row in rows] == ["chat_dev_1"]


@pytest.mark.parametrize("params", [{"persona_instance_id": 7}, {"persona_instance_id": " "}, {"workspace_id": "w"}])
def test_the_chat_list_refuses_a_bad_agent_id(params):
    """KILLING MUTATION (seen red): the type arm of the params guard dropped (``7`` reads as a filter)."""

    reply = _call("runtime.persona.chat.list", params)
    assert reply["error"]["code"] == -32602
    assert reply["error"]["data"]["reason"] == "invalid_params"


def test_the_channel_list_answers_the_frames_channels(two_agents_chatting):
    """KILLING MUTATION (seen red): ``read_operator_channels`` framing the channels without
    ``operator_channel_rows`` (the conversation keeps its transcript fields unflagged)."""

    frame = _frame()
    rows = _result("runtime.operator.channel.list")["operator_channels"]

    assert rows == list(frame["operator_channels"].values())
    assert {DEV, QA} <= {row.get("persona_instance_id") for row in rows}
    assert all(row["conversation"]["messages_evicted"] is True for row in rows if isinstance(row.get("conversation"), dict))


def test_the_instance_list_carries_the_frames_identity_map(monkeypatch):
    """KILLING MUTATION (seen red): ``read_persona_instance_list`` answering ``identity_aliases_for_rows([])``
    -- the alias derived from a live drifted row is lost."""

    _seed_row("personainst_neko_supervisor", persona_id="neko_supervisor", display_name="Neko Supervisor")
    _seed_row("persona_personainst_neko_supervisor", persona_id="neko_supervisor", display_name="Neko Lead")

    frame = _frame()
    answer = _result("runtime.persona.instance.list")

    assert answer["identity_map"] == frame["identity_map"]
    assert answer["identity_map"]["persona_personainst_neko_supervisor"] == "personainst_neko_supervisor"
    assert answer["persona_instances"] == list(frame["persona_instances"].values())


@pytest.mark.parametrize("method", ["runtime.board.list", "runtime.operator.channel.list"])
def test_a_list_read_takes_no_params(method):
    reply = _call(method, {"workspace_id": "foreign"})
    assert reply["error"]["code"] == -32602
    assert reply["error"]["data"]["reason"] == "invalid_params"


@pytest.mark.parametrize(
    "relative",
    [
        "agent_runtime/board_store/summary.py",
        "agent_runtime/board_store/rows.py",
        "agent_runtime/board_store/patches.py",
        "agent_runtime/persona_chat_history/chat_list.py",
        "agent_runtime/operator_channels/listing.py",
    ],
)
def test_the_new_reads_import_nothing_under_the_snapshot(relative):
    """The domain reads stay below the read model; the board store no longer reaches up into it (plan §4)."""

    imported = _imported_modules(ROOT / relative)
    assert imported, relative
    assert not {name for name in imported if name == "agent_runtime.snapshot" or name.startswith("agent_runtime.snapshot.")}
