"""An agent reads a chat as the words in it: no context the turn added, no attached file's text, no secret."""

from __future__ import annotations

import pytest

from agent_runtime.vocabulary import render_runtime_context_envelope


@pytest.fixture
def chat():
    """``(session id, store)`` of a chat in two parts, the second carrying the first one's last message again."""
    from persistence.conversation.messages import NewMessage
    from session_rules.turns import _MERGED_SUMMARY_DELIMITER, SUMMARY_PREFIX
    from tests._downstream.state_db_scope import open_test_store
    from tests.fixtures.storage_seed import seed_session

    root = "persona_chat_personainst_qa_0123456789ab"
    hud = render_runtime_context_envelope(context_id="ctx_qa", revision="hud_0123", delivery="snapshot",
                                         situational_hud_content="the private context")
    db = open_test_store()

    def say(session_id, role, content, **more):
        db.messages.append(session_id, NewMessage(role=role, content=content, **more))

    seed_session(db, root, "agent_runtime_persona_chat")
    say(root, "user", f"count the pelicans\n\n{hud}")
    say(root, "assistant", "")
    say(root, "tool", "seven pelicans, says the tool")
    say(root, "assistant", "(empty)")
    say(root, "user", "never shown", display_kind="hidden")
    say(root, "assistant", "Seven.\npassword: hunter2-pelican")
    say(root, "user", "see @file:/home/me/notes.txt\n\n--- Attached Context ---\nthe file's own words",
        platform_message_id="m-3")
    db.sessions.end(root, "compression")
    seed_session(db, f"{root}_2", "agent_runtime_persona_chat", parent_session_id=root)
    say(f"{root}_2", "user", "see @file:/home/me/notes.txt", platform_message_id="m-3")
    say(f"{root}_2", "assistant", "Read. Pelicans again.\n\n"  # a compression put its summary into this reply's row
        f"{_MERGED_SUMMARY_DELIMITER}\n\n{SUMMARY_PREFIX}\nthe model's own notes", compressed_summary=True)
    yield root, db
    db.close()


@pytest.mark.parametrize("mode", ["strict", "observe"])  # an install is set up in observe
def test_a_thread_is_read_as_its_words(chat, mode, monkeypatch):
    from agent_runtime.chat_history import read_thread

    monkeypatch.setenv("HERMES_REDACTION_MODE", mode)

    root, db = chat
    whole = read_thread(root, session_db=db)
    said = [(row["role"], row["text"]) for row in whole["messages"]]
    assert [role for role, _ in said] == ["operator", "agent", "operator", "agent"]
    assert said[0][1] == "count the pelicans" and said[3][1] == "Read. Pelicans again."
    assert "hunter2" not in str(whole) and whole["redaction_status"] != "safe"
    assert "own words" not in str(whole) and "own notes" not in str(whole)
    assert "/home/me" not in str(whole) and "notes.txt" in said[2][1]

    newest = read_thread(root, session_db=db, limit=3)
    older = read_thread(root, session_db=db, before=newest["next_before"])
    assert older["messages"] + newest["messages"] == whole["messages"] and older["next_before"] is None

    found = read_thread(root, session_db=db, query="PELICANS", limit=1)
    assert "Pelicans again" in found["hits"][0]["snippet"] and found["hits"][0]["open_before"] is None
    [first] = read_thread(root, session_db=db, query="pelicans count", before=found["next_before"])["hits"]
    page = read_thread(root, session_db=db, before=first["open_before"])
    assert [row["id"] for row in page["messages"]] == [first["id"]]
    assert read_thread(root, session_db=db, query="hunter2")["hits"] == []  # what is masked is not found either


def test_words_that_only_name_the_attached_block_stay_whole(chat):
    from agent_runtime.chat_history import read_thread
    from persistence.conversation.messages import NewMessage

    root, db = chat
    typed = "it says\n\n--- Attached Context ---\n\nand then stops"
    db.messages.append(f"{root}_2", NewMessage(role="user", content=typed))
    assert read_thread(root, session_db=db, limit=1)["messages"][0]["text"] == typed


def test_a_thread_that_was_not_read_never_reads_as_an_empty_one(chat):
    from agent_runtime.chat_history import read_thread

    root, db = chat
    assert read_thread("persona_chat_gone")["error_kind"] == "session_not_found"
    assert read_thread(root, session_db=db, before="elsewhere")["error_kind"] == "invalid_cursor"
    assert read_thread(root, session_db=db, query="  ")["error_kind"] == "invalid_request"
    assert read_thread(root, session_db=object())["error_kind"] == "session_db_read_failed"
