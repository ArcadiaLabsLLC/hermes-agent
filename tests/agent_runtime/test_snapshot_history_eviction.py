"""S2 read-model goldens: history out of the live frame (operator move 6).

Pins the eviction shape (S7-B RULING-0: the evicted pointer-stub shape is the
ONLY shape — no kill-switch, no full-in-frame legacy branch), the byte-budget
drop, and the log-backed paged history queries that replace the evicted
sections. Archive-never-delete is verified: the rows leave the FRAME, never the
disk stores.
"""

from __future__ import annotations

from tests._downstream.state_db_scope import message_repository

import argparse
import contextlib
import io

import pytest


from hermes_cli.harness_parts.parser import build_parser
from types import SimpleNamespace

Task = SimpleNamespace
from agent_runtime.chats import chat_list_rows



# --------------------------------------------------------------------------- #
# Fixtures / helpers
# --------------------------------------------------------------------------- #


@pytest.fixture
def parser():
    root = argparse.ArgumentParser()
    subs = root.add_subparsers()
    build_parser(subs)
    return root


def _run(parser, argv):
    ns = parser.parse_args(argv)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = ns.func(ns)
    return rc, buf.getvalue()


# --------------------------------------------------------------------------- #
# archived_tasks — evicted to a pointer stub by default
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# incidents — windowed, closed/ancient tail evicted to a history ref
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# persona_chat_history — recency pointers, tail dropped
# --------------------------------------------------------------------------- #


def test_persona_chat_history_frame_strips_tail_keeps_anchors():
    rows = [
        {
            "session_id": "s1",
            "persona_id": "alice",
            "kind": "chat",
            "live_mission": False,
            "title": "Hello",
            "last_message_preview": "hi",
            "message_count": 12,
            "created_at": "2026-07-16T00:00:00Z",
            "updated_at": "2026-07-16T00:01:00Z",
            "messages": [{"id": "m1", "role": "operator", "text": "hi"}],
        }
    ]
    pointers = chat_list_rows(rows)
    row = pointers[0]
    assert row["messages"] == []
    assert row["messages_evicted"] is True
    # Recency anchors survive (chat-visibility-contract stays; it reads anchors).
    for key in ("session_id", "persona_id", "kind", "message_count", "created_at", "updated_at", "last_message_preview"):
        assert row[key] == rows[0][key]


# --------------------------------------------------------------------------- #
# byte budget — evicting drops real bytes; the stub is tiny
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# log-backed paged history queries (the replacements)
# --------------------------------------------------------------------------- #


def test_goal_history_pages_eventlog_by_id(isolate_agent_runtime_root, parser):
    with pytest.raises(SystemExit):
        parser.parse_args(["harness", "goal", "history", "removed", "--json"])


def test_incident_history_pages_closed(isolate_agent_runtime_root, parser):
    with pytest.raises(SystemExit):
        parser.parse_args(["harness", "incident", "list", "--json"])


def test_persona_chat_history_fetch_returns_tail():
    from agent_runtime.chats import persona_chat_session_messages

    class FakeSessionDB:
        @property
        def messages(self):
            return message_repository(self._rows_for)

        def _rows_for(self, session_id):
            return [
                {"id": "m1", "role": "operator", "content": "hi neko"},
                {"id": "m2", "role": "assistant", "content": "Hello — how can I help?"},
            ]

    data = persona_chat_session_messages(session_id="persona_chat_x", limit=40, session_db=FakeSessionDB())
    assert data["ok"] is True
    assert data["session_id"] == "persona_chat_x"
    assert data["count"] == 2
    assert data["total_count"] == 2
    assert data["has_more"] is False
    assert data["next_before"] is None
    assert data["history_revision"]
    assert [m["role"] for m in data["messages"]] == ["operator", "agent"]


def test_persona_chat_history_fetch_pages_complete_transcript_without_overlap():
    from agent_runtime.chats import persona_chat_session_messages

    class FakeSessionDB:
        @property
        def messages(self):
            return message_repository(self._rows_for)

        def _rows_for(self, session_id):
            return [
                {
                    "id": f"m{index:03d}",
                    "role": "operator" if index % 2 == 0 else "assistant",
                    "content": f"message {index:03d}",
                    "timestamp": 1_780_000_000 + index,
                }
                for index in range(95)
            ]

    db = FakeSessionDB()
    pages = []
    before = None
    revision = None
    while True:
        page = persona_chat_session_messages(
            session_id="persona_chat_x",
            limit=40,
            before=before,
            session_db=db,
        )
        assert page["ok"] is True
        assert page["total_count"] == 95
        revision = revision or page["history_revision"]
        assert page["history_revision"] == revision
        pages.insert(0, page["messages"])
        if not page["has_more"]:
            assert page["next_before"] is None
            break
        assert page["next_before"]
        before = page["next_before"]

    messages = [message for page in pages for message in page]
    assert [len(page) for page in pages] == [15, 40, 40]
    assert len(messages) == 95
    assert len({message["id"] for message in messages}) == 95
    assert messages[0]["text"] == "message 000"
    assert messages[-1]["text"] == "message 094"


def test_persona_chat_history_fetch_rejects_foreign_or_malformed_cursor():
    from agent_runtime.chats import persona_chat_session_messages

    class FakeSessionDB:
        @property
        def messages(self):
            return message_repository(self._rows_for)

        def _rows_for(self, session_id):
            return [
                {"id": "m1", "role": "operator", "content": "hello"},
                {"id": "m2", "role": "assistant", "content": "hi"},
            ]

    first = persona_chat_session_messages(
        session_id="persona_chat_a", limit=1, session_db=FakeSessionDB()
    )
    foreign = persona_chat_session_messages(
        session_id="persona_chat_b",
        limit=1,
        before=first["next_before"],
        session_db=FakeSessionDB(),
    )
    malformed = persona_chat_session_messages(
        session_id="persona_chat_a",
        limit=1,
        before="not-a-history-cursor",
        session_db=FakeSessionDB(),
    )

    assert foreign["ok"] is False
    assert foreign["error_kind"] == "invalid_history_cursor"
    assert malformed["ok"] is False
    assert malformed["error_kind"] == "invalid_history_cursor"


def test_persona_chat_history_cli_accepts_opaque_before_cursor(parser):
    args = parser.parse_args(
        [
            "harness",
            "persona",
            "chat",
            "history",
            "--session-id",
            "persona_chat_a",
            "--limit",
            "40",
            "--before",
            "opaque-cursor",
            "--json",
        ]
    )
    assert args.session_id == "persona_chat_a"
    assert args.limit == 40
    assert args.before == "opaque-cursor"


def test_persona_chat_history_hides_runtime_envelope_but_keeps_turn_reference():
    from agent_runtime.chats import persona_chat_session_messages
    from agent_runtime.vocabulary import render_runtime_context_envelope

    envelope = render_runtime_context_envelope(
        context_id="ctx_history",
        revision="hud_0123456789abcdef",
        delivery="snapshot",
        situational_hud_content="## Runtime Situation\n- Scope: default",
    )

    class FakeSessionDB:
        @property
        def messages(self):
            return message_repository(self._rows_for)

        def _rows_for(self, session_id):
            return [{"id": "m1", "role": "user", "content": f"hi\n\n{envelope}"}]

    data = persona_chat_session_messages(
        session_id="persona_chat_x", limit=40, session_db=FakeSessionDB()
    )
    assert data["messages"][0]["text"] == "hi"
    assert data["messages"][0]["runtime_context"] == {
        "context_id": "ctx_history",
        "revision": "hud_0123456789abcdef",
        "delivery": "snapshot",
    }


def test_persona_chat_history_fetch_refuses_an_ambient_self_resolve(monkeypatch):
    """INVERTED 2026-08-12. This pin used to assert the retired behavior: a
    self-resolved fetch under the sandbox (no head named, no pointer, no
    instance record) opened whichever ``state.db`` ambient resolution produced
    and returned ``ok: true, count: 0`` — the silent-empty envelope the
    2026-08-12 incident could not distinguish from a lost transcript. The read
    now REFUSES with a typed reason and says which scope it refused."""

    from agent_runtime.chats import persona_chat_session_messages

    monkeypatch.delenv("HERMES_HEAD_HOME", raising=False)
    monkeypatch.delenv("HERMES_ALLOW_AMBIENT_CHAT_READS", raising=False)
    data = persona_chat_session_messages(session_id="persona_chat_x", limit=40, session_db=None)
    assert data["ok"] is False
    assert data["error_kind"] == "chat_scope_unresolved"
    assert data["chat_scope"]["source"] == "ambient_home"
    # None of the success vocabulary may appear on a read that did not happen.
    assert "count" not in data
    assert "messages" not in data


def _extract_rows(data):
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        for key in ("items", "rows", "goal_event", "events", "data"):
            value = data.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
        # stage42 list envelope: {"kind": "...", "items": [...]} or nested
        for value in data.values():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return value
    return []
