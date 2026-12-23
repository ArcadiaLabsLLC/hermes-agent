"""Where a page of a long chat begins; its rows and whose it is: ``test_authority_compressed_chat``, ``_chat_owner``."""

import pytest

from agent_runtime.chat_history import read_chat_page
from hermes_constants import get_hermes_home
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from session_rules.turns import MAX_ITERATIONS_SUMMARY_REQUEST
from tests._downstream.state_db_scope import open_test_store


def test_a_page_begins_with_the_message_its_first_turn_answers():
    db = open_test_store(db_path=get_hermes_home() / "state.db")
    try:
        db.sessions.create(NewSession(session_id="chat", source="gui"))
        for role, text, marks in (
                ("user", "first", None), ("assistant", "one", None),
                ("user", "second", {"submission_id": "s2"}), ("assistant", "two", None),
                ("user", "and this", {"steering": True}), ("assistant", "three", None),
                ("user", MAX_ITERATIONS_SUMMARY_REQUEST, None), ("assistant", "closing words", None)):
            db.messages.append("chat", NewMessage(role=role, content=text, display_metadata=marks))
    finally:
        db.close()

    # MUTATION: keep the 200 rows it reads on by whole and the page asked for one row begins with "first".
    for limit in (1, 2, 3, 4, 5, 6):
        page = read_chat_page({"limit": limit}, session_id="chat")
        assert [row["content"] for row in page["messages"]][::5] == ["second", "closing words"], limit
    older = read_chat_page({"limit": 1, "cursor": page["next_cursor"]}, session_id="chat")
    assert [row["content"] for row in older["messages"]] == ["first", "one"] and older["next_cursor"] is None
    with pytest.raises(ValueError):
        read_chat_page({"limit": 501}, session_id="chat")
