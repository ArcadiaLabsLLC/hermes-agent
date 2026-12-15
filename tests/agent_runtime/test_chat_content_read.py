"""Full content uses the real RPC and the same scoped SQLite transcript as history."""

from agent_runtime.upstream_doors import transcript_rows
from contextlib import closing
import json
import pytest

from agent_runtime.upstream_doors import session_store
from agent_runtime.serve import serve_rpc
from agent_runtime.serve import ERR_CONFLICT, ERR_INVALID_PARAMS
from agent_runtime.chats import CONTENT_WINDOW_CHARS
from tests._downstream.state_db_scope import open_test_store
from persistence.conversation.messages import NewMessage
from tests.agent_runtime.test_operator_conversation_attachment import fixture, call


def _read(params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "content",
        "method": "runtime.persona.chat.content", "params": params})


def test_history_preview_and_all_windows_preserve_full_multiline_unicode(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Test")
    text = "  local value = 1  \n\treturn value\n🌍\n\n\n\n\n" * 1800 + "TAIL  \n"
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.messages.append(target["session_id"], NewMessage(role="assistant", content=text))
    row = call("read", target)["result"]["messages"][-1]
    assert row["text_truncated"] is True
    assert row["text_total_chars"] == len(text)
    assert text.startswith(row["text"]) and len(row["text"]) <= 20_000
    reference = row["content_ref"]
    from agent_runtime.chats.console.operator_channels.history_messages import _conversation_history_message
    displayed = _conversation_history_message(row, channel_id="test", index=0,
        persona_id="builder", persona_instance_id=target["persona_instance_id"])
    preview_matches = displayed["display_text"] == row["text"]
    assert preview_matches, "operator projection changed the curated preview"
    assert displayed["content_ref"] == reference
    offset = 0
    chunks = []
    while True:
        answer = _read({**target, "content_ref": reference, "offset": offset})["result"]
        assert answer["offset"] == offset
        assert len(answer["text"]) <= CONTENT_WINDOW_CHARS
        assert answer["total_chars"] == len(text)
        chunks.append(answer["text"])
        if answer["next_offset"] is None:
            break
        reference, offset = answer["content_ref"], answer["next_offset"]
    assert "".join(chunks) == text
    refused = _read({**target, "content_ref": {**reference, "revision": "changed"}, "offset": 1})
    assert refused["error"]["data"]["reason"] == "content_changed"
    assert refused["error"]["code"] == ERR_CONFLICT


def test_native_tool_read_redacts_and_is_scoped_to_the_requested_session(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Test")
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.messages.append(target['session_id'], NewMessage.from_live(dict(tool_calls=[{'id': 'real-call', 'type': 'function', 'function': {'name': 'inspect', 'arguments': json.dumps({'api_key': 'fixture-private', 'source': 'x' * 30000})}}], role='assistant', content=None)))
        db.messages.append(
            target["session_id"],
            NewMessage(tool_call_id="real-call", tool_name="inspect", role="tool", content="full result " * 3000),
        )
        session_store(db).sessions.patch_model_config(target["session_id"], {"client_scope": "a" * 64})
    for kind in ("tool_input", "tool_result"):
        params = {**target, "client_scope": "a" * 64, "content_ref": {"kind": kind, "id": "real-call"}}
        result = _read(params)["result"]
        assert result["next_offset"] is not None
        assert "fixture-private" not in result["text"]
        assert _read({**params, "client_scope": "b" * 64})["error"]["data"]["reason"] == "conversation_owner_changed"
        assert _read({**params, "content_ref": {"kind": kind, "id": "foreign-call"}})["error"]["data"]["reason"] == "content_unavailable"


def test_invalid_windows_and_unreadable_references_are_typed_refusals(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Test")
    for patch in ({"content_ref": {"kind": [], "id": "id"}}, {"offset": -1}, {"offset": True}):
        params = {**target, "content_ref": {"kind": "message", "id": "missing"}, **patch}
        assert _read(params)["error"]["data"]["reason"] == "invalid_content_request"


def test_archived_display_history_is_readable_but_hidden_rows_are_not(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Test")
    body = "Original reply\n" * 2000
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.messages.append(target["session_id"], NewMessage(role="assistant", content=body))
        session_store(db).messages.compact(target["session_id"], [NewMessage.from_live(
            {"role": "user", "content": "internal handoff", "display_kind": "hidden"})])
        db.messages.append(
            target["session_id"],
            NewMessage(tool_call_id="hidden", display_kind="hidden", role="tool", content="hidden result"),
        )
    rows = call("read", target)["result"]["messages"]
    row = next(row for row in rows if row.get("text_truncated"))
    result = _read({**target, "content_ref": row["content_ref"]})["result"]
    assert result["text"] == body[:CONTENT_WINDOW_CHARS]
    assert all("internal handoff" not in row["text"] for row in rows)
    refused = _read({**target, "content_ref": {"kind": "tool_result", "id": "hidden"}})
    assert refused["error"]["data"]["reason"] == "content_unavailable"


def test_a_carried_message_keeps_its_reference_across_compaction(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Test")
    body = "Original reply\n" * 2000
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.messages.append(target["session_id"], NewMessage(role="assistant", content=body))
        original = transcript_rows(db, target["session_id"])[-1]
    reference = call("read", target)["result"]["messages"][-1]["content_ref"]
    assert reference["id"] == original["message_uid"]
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        session_store(db).messages.compact(target["session_id"], [NewMessage.from_live(original)],
                                           carried_tail_count=1)
    result = _read({**target, "content_ref": {**reference, "unused": "x" * 30000}})["result"]
    assert result["text"] == body[:CONTENT_WINDOW_CHARS]
    assert result["content_ref"] == reference


def test_database_read_failure_is_unavailable_not_an_empty_result(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Test")
    def fail(*args, **kwargs):
        raise OSError("fixture-secret must not appear in the refusal")
    from persistence.sqlite.conversation.messages import SQLiteMessageRepository
    monkeypatch.setattr(SQLiteMessageRepository, "read_transcript", fail)
    answer = _read({**target, "content_ref": {"kind": "tool_result", "id": "call"}})
    assert answer["error"]["data"]["reason"] == "content_unavailable"
    assert "fixture-secret" not in json.dumps(answer)


@pytest.mark.parametrize("revision", [None, "", 42, [], {}])
def test_invalid_revision_is_refused_before_opening_storage(monkeypatch, revision):
    from agent_runtime.chats.sessions.persona_chat_history import content
    def forbidden(*args, **kwargs):
        pytest.fail("invalid continuation opened storage")
    monkeypatch.setattr(content, "existing_chat_session", forbidden)
    answer = _read({"session_id": "session", "content_ref": {
        "kind": "message", "id": "row", "revision": revision}, "offset": 1})
    assert answer["error"]["code"] == ERR_INVALID_PARAMS
    assert answer["error"]["data"]["reason"] == "invalid_content_request"


@pytest.mark.parametrize("observe", [False, True])
def test_history_and_full_read_share_the_same_redacted_display(tmp_path, monkeypatch, observe):
    from agent_runtime.chats.sessions.persona_chat_history import text as text_policy
    from agent_runtime.chats.console.operator_channels.history_messages import _conversation_history_message
    monkeypatch.setattr(text_policy, "redaction_observe_enabled", lambda: observe)
    target = fixture(tmp_path / "home", monkeypatch, "Test")
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.messages.append(
            target["session_id"],
            NewMessage(role="assistant", content="  Example  \napi_key=fixture-secret\n\n\n\nSafe tail  "),
        )
    row = call("read", target)["result"]["messages"][-1]
    displayed = _conversation_history_message(row, channel_id="test", index=0,
        persona_id="builder", persona_instance_id=target["persona_instance_id"])
    answer = _read({**target, "content_ref": {"kind": "message", "id": row["id"]}})["result"]
    assert answer["text"] == row["text"] == displayed["display_text"]
    assert "fixture-secret" not in answer["text"]
    assert ("Safe tail" in answer["text"]) is observe


def test_tool_io_argv_door_returns_the_full_redacted_halves_by_tool_call_id(tmp_path, monkeypatch, capsys):
    """RT-CHAT-HISTORY-TOOL-IO-CUT: ``persona chat tool-io`` joins the element's id to SessionDB's full copy."""
    import argparse

    from hermes_cli.harness_parts.parser.persona import _add_persona_chat_and_model_verbs

    target = fixture(tmp_path / "home", monkeypatch, "Test")
    arguments = json.dumps({"api_key": "fixture-private", "source": "x" * 3000})
    result_body = "full result " * 300
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.messages.append(target['session_id'], NewMessage.from_live(dict(tool_calls=[{'id': 'real-call', 'type': 'function', 'function': {'name': 'inspect', 'arguments': arguments}}], role='assistant', content=None)))
        db.messages.append(
            target["session_id"],
            NewMessage(tool_call_id="real-call", tool_name="inspect", role="tool", content=result_body),
        )
    parser = argparse.ArgumentParser(prog="persona")
    _add_persona_chat_and_model_verbs(parser.add_subparsers(dest="persona_command"))
    args = parser.parse_args(["chat", "tool-io", "--session-id", target["session_id"],
                              "--tool-call-id", "real-call", "--json"])
    assert args.func(args) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["tool_call_id"] == "real-call"
    assert answer["tool_result"]["text"] == result_body  # whole, not the 1800-char element cut
    assert answer["tool_input"]["total_chars"] > 3000
    assert "fixture-private" not in answer["tool_input"]["text"]
    assert answer["chat_scope"]
    missing = parser.parse_args(["chat", "tool-io", "--session-id", target["session_id"],
                                 "--tool-call-id", "foreign-call", "--json"])
    assert missing.func(missing) == 2
    refused = json.loads(capsys.readouterr().out)
    assert refused["tool_input"]["error_kind"] == "content_unavailable"
