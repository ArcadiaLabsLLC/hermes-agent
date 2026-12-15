"""The boards, the chat list, the operator channels and the identity lookup: lean, scoped calls.

Rows RT-PKG-ETERNIA-LISTS-BOARDS-WITH-ONE-CALL, RT-PKG-ETERNIA-LISTS-AN-AGENTS-CHATS-WITH-ONE-CALL and
RT-PKG-ETERNIA-LISTS-OPERATOR-CHANNELS-AND-THE-IDENTITY-MAP-WITH-ONE-CALL. Owner 2026-12-03: a list call
returns ids with a short summary, scoped to what a screen shows; with no scope, the 5 most recent. One
fixture builds both the frame and the call: each lean row's fields are the frame's values for that id,
and each detail call answers the frame's row. The domain reads never reach into
``agent_runtime.snapshot`` (plan ``hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

from tests._downstream.state_db_scope import message_repository, session_record, list_entries

import pytest

from agent_runtime.serve import serve_rpc

DEV = "personainst_dev_agent_1"
QA = "personainst_qa_agent_1"


def _result(method: str, params: dict | None = None) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


class _FakeSessionDB:
    def __init__(self, sessions):
        self._session_rows = sessions

    def close(self):
        return None

    @property
    def sessions(self):
        return self

    def list_sessions(self, query, window):
        return list_entries(self._session_rows[window.offset:][:window.limit])

    def get(self, session_id):
        return session_record(self._row(session_id))

    def _row(self, session_id):
        for session in self._session_rows:
            if session.get("id") == session_id:
                return dict(session)
        return None

    @property
    def messages(self):
        return message_repository(self._rows_for)

    def _rows_for(self, session_id):
        return []


@pytest.fixture
def two_agents_chatting(monkeypatch):
    """Two agents, each with an open chat in one chat store the frame and the calls both read."""

    from agent_runtime.chats.sessions import chat_session_db
    from agent_runtime.agents import PersonaInstanceStore

    db = _FakeSessionDB([
        {"id": "chat_dev_1", "title": "Dev chat", "preview": "api_key: sk-live-abcdefghijklmnop",
         "message_count": 2, "started_at": 100, "last_active": 300},
        {"id": "chat_qa_1", "title": "QA chat", "preview": "hello", "message_count": 1,
         "started_at": 110, "last_active": 200},
    ])
    monkeypatch.setattr(chat_session_db, "open_chat_session_db", lambda scope=None, **_access: db)
    store = PersonaInstanceStore()
    store.open_chat(persona_id="dev", persona_instance_id=DEV, session_id="chat_dev_1")
    store.open_chat(persona_id="qa", persona_instance_id=QA, session_id="chat_qa_1")
    return db



pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


@pytest.mark.parametrize(
    "method,params",
    [("runtime.board.get", {"board_id": "board_nope"}), ("runtime.operator.channel.get", {"channel_id": "chan_nope"})],
)
def test_an_unknown_id_is_not_found(method, params):
    """KILLING MUTATION (seen red): ``_detail_read`` answering ``{field: None}`` for a missing id."""

    reply = _call(method, params)
    assert reply["error"]["code"] == 4001
    assert reply["error"]["data"]["reason"] == "not_found"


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


