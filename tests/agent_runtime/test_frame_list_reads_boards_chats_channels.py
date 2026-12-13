"""The boards, the chat list, the operator channels and the identity lookup: lean, scoped calls.

Rows RT-PKG-ETERNIA-LISTS-BOARDS-WITH-ONE-CALL, RT-PKG-ETERNIA-LISTS-AN-AGENTS-CHATS-WITH-ONE-CALL and
RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL. Owner 2026-12-03: a list call
returns ids with a short summary, scoped to what a screen shows; with no scope, the 5 most recent. One
fixture builds both the frame and the call: each lean row's fields are the frame's values for that id,
and each detail call answers the frame's row. The domain reads never reach into
``agent_runtime.snapshot`` (plan ``hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.vocabulary import to_jsonable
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
    from agent_runtime.chats.sessions import chat_session_db
    from agent_runtime.agents import PersonaInstanceStore

    db = _FakeSessionDB([
        {"id": "chat_dev_1", "title": "Dev chat", "preview": "api_key: sk-live-abcdefghijklmnop",
         "message_count": 2, "started_at": 100, "last_active": 300},
        {"id": "chat_qa_1", "title": "QA chat", "preview": "hello", "message_count": 1,
         "started_at": 110, "last_active": 200},
    ])
    monkeypatch.setattr(chat_session_db, "open_chat_session_db", lambda scope=None, **_access: db)
    monkeypatch.setattr(snapshot_module.details, "_default_persona_session_db", lambda: db)
    store = PersonaInstanceStore()
    store.open_chat(persona_id="dev", persona_instance_id=DEV, session_id="chat_dev_1")
    store.open_chat(persona_id="qa", persona_instance_id=QA, session_id="chat_qa_1")
    return db


def _lean_of(frame_row: dict, lean: dict) -> dict:
    # The frame sets ``holder_retired`` only on a retired holder's row; the list answers it either way.
    return {key: frame_row.get(key) is True if key == "holder_retired" else frame_row.get(key) for key in lean}


@pytest.fixture
def boards_in_two_workspaces():
    from agent_runtime.install_roots import paths
    from agent_runtime.board import BoardStore
    from agent_runtime.store import WorkspaceStore

    workspaces = WorkspaceStore()
    live = workspaces.create(name="Live team")
    gone = workspaces.create(name="Gone team")
    many = workspaces.create(name="Many boards")
    boards = BoardStore()
    board = boards.ensure_default_board(live.id)
    boards.add_card(board_id=board.board_id, title="Rotate api_key: sk-live-abcdefghijklmnop")
    boards.add_card(board_id=board.board_id, title="Second card")
    boards.ensure_default_board(gone.id)
    workspaces.archive(gone.id)
    for index in range(5):
        boards.create(workspace_id=many.id, title=f"Extra {index}")
    broken = paths.boards_root() / "board_broken"
    broken.mkdir(parents=True)
    (broken / "board.json").write_text("{not json", encoding="utf-8")
    return {"live": live.id, "gone": gone.id, "many": many.id, "board": board.board_id}


def test_a_board_list_row_is_the_frames_board_for_that_id(boards_in_two_workspaces):
    """KILLING MUTATION (lane w1127m-hmreads2, seen red): ``read_board_list`` listing the workspaces
    without the archived ones -- the archived workspace's board reads ``orphaned`` on the call alone."""

    ids = boards_in_two_workspaces
    frame = _frame()
    for workspace_id in (ids["live"], ids["gone"]):
        answer = _result("runtime.board.list", {"workspace_id": workspace_id})
        (row,) = answer["boards"]
        assert set(row) == {"board_id", "workspace_id", "title", "revision", "updated_at", "orphaned"}
        assert row == _lean_of(frame["boards"][row["board_id"]], row)
        assert row["orphaned"] is False
        assert answer["boards_unreadable"] == frame["boards_unreadable"] == 1
    assert len(_result("runtime.board.list", {"workspace_id": ids["many"]})["boards"]) == 5


def test_an_unscoped_board_list_is_the_five_newest(boards_in_two_workspaces):
    """KILLING MUTATION (seen red): ``read_board_list`` returning every board when unscoped."""

    frame = _frame()
    rows = _result("runtime.board.list")["boards"]

    newest = sorted(frame["boards"].values(), key=lambda b: (b["updated_at"], b["board_id"]), reverse=True)[:5]
    assert len(frame["boards"]) == 7
    assert [row["board_id"] for row in rows] == [board["board_id"] for board in newest]


def test_a_boards_detail_is_the_frames_board(boards_in_two_workspaces):
    frame = _frame()
    board = _result("runtime.board.get", {"board_id": boards_in_two_workspaces["board"]})["board"]

    assert board == frame["boards"][boards_in_two_workspaces["board"]]
    assert next(card["title"] for card in board["cards"]) == "Rotate api_key: [redacted]"


@pytest.mark.parametrize(
    "method,params",
    [("runtime.board.get", {"board_id": "board_nope"}), ("runtime.operator.channel.get", {"channel_id": "chan_nope"})],
)
def test_an_unknown_id_is_not_found(method, params):
    """KILLING MUTATION (seen red): ``_detail_read`` answering ``{field: None}`` for a missing id."""

    reply = _call(method, params)
    assert reply["error"]["code"] == 4001
    assert reply["error"]["data"]["reason"] == "not_found"


def test_one_agents_chat_list_is_its_own_chats(two_agents_chatting):
    """KILLING MUTATION (seen red): ``read_persona_chat_list`` passing no ``only_instance_ids``."""

    frame = _frame()
    by_session = {row["session_id"]: row for row in frame["persona_chat_history"]}
    rows = _result("runtime.persona.chat.list", {"persona_instance_id": DEV})["chats"]

    assert [row["session_id"] for row in rows] == ["chat_dev_1"]
    assert set(rows[0]) == {"session_id", "persona_instance_id", "title", "state", "updated_at", "clarify_token",
                            "holder_retired"}
    assert rows[0] == _lean_of(by_session["chat_dev_1"], rows[0])


def test_an_unscoped_chat_list_is_the_five_newest(monkeypatch):
    """KILLING MUTATION (seen red): ``read_persona_chat_list`` keeping every row when unscoped."""

    import agent_runtime.snapshot as snapshot_module
    from agent_runtime.chats.sessions import chat_session_db
    from agent_runtime.agents import PersonaInstanceStore

    sessions = [
        {"id": f"chat_{n}", "title": f"Chat {n}", "preview": "", "message_count": 1,
         "started_at": 100 + n, "last_active": 1000 + n}
        for n in range(7)
    ]
    db = _FakeSessionDB(sessions)
    monkeypatch.setattr(chat_session_db, "open_chat_session_db", lambda scope=None, **_access: db)
    monkeypatch.setattr(snapshot_module.details, "_default_persona_session_db", lambda: db)
    store = PersonaInstanceStore()
    for n in range(7):
        store.open_chat(persona_id="dev", persona_instance_id=f"personainst_dev_agent_{n + 1}", session_id=f"chat_{n}")

    frame = _frame()
    by_session = {row["session_id"]: row for row in frame["persona_chat_history"]}
    rows = _result("runtime.persona.chat.list")["chats"]

    assert len(by_session) == 7
    assert [row["session_id"] for row in rows] == ["chat_6", "chat_5", "chat_4", "chat_3", "chat_2"]
    assert all(row == _lean_of(by_session[row["session_id"]], row) for row in rows)


@pytest.mark.parametrize(
    "method,params",
    [
        ("runtime.persona.chat.list", {"persona_instance_id": 7}),
        ("runtime.persona.chat.list", {"persona_instance_id": " "}),
        ("runtime.persona.chat.list", {"workspace_id": "w"}),
        ("runtime.board.list", {"workspace_id": ["w"]}),
        ("runtime.board.get", {}),
        ("runtime.operator.channel.get", {"channel_id": 3}),
        ("runtime.operator.channel.list", {"workspace_id": "w"}),
        ("runtime.persona.instance.resolve", {"persona_instance_ids": "personainst_x"}),
        ("runtime.persona.instance.resolve", {"persona_instance_ids": []}),
    ],
)
def test_a_lean_call_refuses_a_bad_param(method, params):
    """KILLING MUTATION (seen red): ``_id_param``'s type arm dropped (``7`` reads as an id)."""

    reply = _call(method, params)
    assert reply["error"]["code"] == -32602
    assert reply["error"]["data"]["reason"] == "invalid_params"


def test_a_channel_list_row_is_the_frames_channel_for_that_id(two_agents_chatting):
    frame = _frame()
    rows = _result("runtime.operator.channel.list")["channels"]

    assert [row["channel_id"] for row in rows] == list(frame["operator_channels"])
    assert {DEV, QA} <= {row["persona_instance_id"] for row in rows}
    for row in rows:
        assert set(row) == {"channel_id", "persona_instance_id", "persona_id", "session_id", "display_name", "state",
                            "conversation_status"}
        assert row == _lean_of(frame["operator_channels"][row["channel_id"]], row)


def test_a_channels_detail_is_the_frames_channel(two_agents_chatting):
    """KILLING MUTATION (seen red): ``read_operator_channels`` without ``operator_channel_rows``
    (the conversation keeps its transcript fields unflagged)."""

    frame = _frame()
    channel_id = next(cid for cid, row in frame["operator_channels"].items() if row["persona_instance_id"] == DEV)
    channel = _result("runtime.operator.channel.get", {"channel_id": channel_id})["channel"]

    assert channel == frame["operator_channels"][channel_id]
    assert channel["conversation"]["messages_evicted"] is True


def test_an_id_resolves_as_the_frames_identity_map():
    """KILLING MUTATION (seen red): ``resolve_persona_instance_ids`` passing ``[]`` (the registry alone)
    -- the alias derived from a live drifted row is lost."""

    _seed_row("personainst_neko_supervisor", persona_id="neko_supervisor", display_name="Neko Supervisor")
    _seed_row("persona_personainst_neko_supervisor", persona_id="neko_supervisor", display_name="Neko Lead")

    frame = _frame()
    asked = ["persona_personainst_neko_supervisor", "personainst_neko_supervisor", "personainst_unknown"]
    canonical = _result("runtime.persona.instance.resolve", {"persona_instance_ids": asked})["canonical"]

    assert canonical == {instance_id: frame["identity_map"].get(instance_id, instance_id) for instance_id in asked}
    assert canonical["persona_personainst_neko_supervisor"] == "personainst_neko_supervisor"


@pytest.mark.parametrize(
    "relative",
    [
        "agent_runtime/board/summary.py",
        "agent_runtime/board/rows.py",
        "agent_runtime/board/patches.py",
        "agent_runtime/chats/sessions/persona_chat_history/chat_list.py",
        "agent_runtime/chats/console/operator_channels/listing.py",
        "agent_runtime/chats/sessions/persona_chat_history/trace.py",
        "agent_runtime/agents/identity/persona_assignments/identity_lookup.py",
        "agent_runtime/serve/rpc/serve_rpc/reads.py",
    ],
)
def test_the_new_reads_import_nothing_under_the_snapshot(relative):
    """The domain reads stay below the read model; the board store no longer reaches up into it (plan §4)."""

    imported = _imported_modules(ROOT / relative)
    assert imported, relative
    assert not {name for name in imported if name == "agent_runtime.snapshot" or name.startswith("agent_runtime.snapshot.")}
