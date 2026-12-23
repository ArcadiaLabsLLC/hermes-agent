"""An archived chat in the account's chat list (row ``RT-A-PERSONA-CHAT-CAN-BE-ARCHIVED-AND-RECOVERED``)."""

from __future__ import annotations

from contextlib import closing

from agent_runtime.chat_binding import default_persona_session_db
from agent_runtime.upstream_doors import session_db_execute_write
from tests.agent_runtime.placed_agent import chat_head, placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.agent_runtime.test_instance_history import OTHER, create, read_history


def _archive(session_id: str, archived: int = 1, *, swept: int = 0) -> None:
    with closing(default_persona_session_db()) as db:
        session_db_execute_write(db, lambda conn: conn.execute(
            "UPDATE sessions SET archived=?, auto_archived=? WHERE id=?", (archived, swept, session_id)))


def _listed(**params) -> set[str]:
    return {row["session_id"] for row in read_history(**params)["result"]["conversations"]}


def test_an_archived_chat_leaves_the_history_and_comes_back(placed_agent):  # noqa: F811
    saved, loaded = create(placed_agent, "first"), create(placed_agent, "second")
    assert {saved, loaded} <= _listed()
    _archive(saved)
    assert saved not in _listed() and loaded in _listed()
    rows = read_history(include_archived=True)["result"]["conversations"]
    assert next(row for row in rows if row["session_id"] == saved)["state"] == "archived"
    _archive(saved, 0)
    assert saved in _listed()


def test_archive_only_pages_deliberate_archives_for_the_current_account(placed_agent):  # noqa: F811
    first, second = create(placed_agent, "first-archive"), create(placed_agent, "second-archive")
    other = create(placed_agent, "other-archive", OTHER)
    idle, live = create(placed_agent, "idle"), create(placed_agent, "live")
    for saved in (first, second, other):
        _archive(saved)
    _archive(idle, swept=1)  # the idle sweep's, not the person's

    page = read_history(archived_only=True, limit=1)["result"]
    cursor = page["next_cursor"]
    assert len(page["conversations"]) == 1 and cursor is not None
    assert "error" in read_history(before=cursor, limit=1)
    last = read_history(archived_only=True, before=cursor, limit=1)["result"]
    assert last["next_cursor"] is None
    assert {row["session_id"] for row in page["conversations"] + last["conversations"]} == {first, second}
    assert {live, idle} <= _listed()
    _archive(first, 0)
    assert _listed(archived_only=True) == {second}
