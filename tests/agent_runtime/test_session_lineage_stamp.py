"""The SessionDB lineage stamp moves on every message write and on nothing else (plan S1)."""
from __future__ import annotations

from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

from agent_runtime.upstream_doors import session_db_execute_write, session_db_read_all, session_store
from tests._downstream.state_db_scope import open_test_store

from agent_runtime.chats import TRIGGER_NAMES, lineage_stamp


def _chain(db):
    """root --compression--> tip (live)."""
    db.sessions.create(NewSession(session_id="root", source="tui"))
    db.messages.append("root", NewMessage(role="user", content="the start"))
    db.messages.append("root", NewMessage(role="assistant", content="first answer"))
    db.sessions.end("root", "compression")
    db.sessions.create(NewSession(session_id="tip", source="tui", parent_session_id="root"))
    db.messages.append("tip", NewMessage(role="user", content="continued"))


def _user_row(db, session_id):
    return next(m["id"] for m in transcript_rows(db, session_id) if m["role"] == "user")


def test_stamp_spans_the_compression_lineage_and_is_stable_without_writes(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    first = lineage_stamp(db, "root")
    assert first.tip == "tip"
    assert first.sessions == ("root", "tip")
    assert lineage_stamp(db, "root") == first
    assert lineage_stamp(db, "tip") == first
    db.close()


def test_an_insert_moves_the_stamp(tmp_path):
    """Positive control: the INSERT trigger is wired at all."""
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    before = lineage_stamp(db, "root")
    db.messages.append("tip", NewMessage(role="assistant", content="reply"))
    assert lineage_stamp(db, "root") != before
    db.close()


def test_an_in_place_content_update_moves_the_stamp(tmp_path):
    """Killing mutation: drop the UPDATE trigger -> an in-place repair leaves the stamp equal."""
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    before = lineage_stamp(db, "root")
    assert session_store(db).messages.set_user_message_content("tip", _user_row(db, "tip"), "rewritten prompt") is True
    after = lineage_stamp(db, "root")
    assert after != before
    assert after.revisions[1] > before.revisions[1]
    db.close()


def test_an_ancestor_flip_moves_the_stamp(tmp_path):
    """A write to a compressed ancestor, not the tip, still moves the lineage stamp."""
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    before = lineage_stamp(db, "root")
    assert session_store(db).messages.deactivate_message("root", _user_row(db, "root")) is True
    after = lineage_stamp(db, "root")
    assert after.tip == before.tip and after.revisions[0] > before.revisions[0]
    db.close()


def test_a_delete_moves_the_stamp(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    before = lineage_stamp(db, "root")
    row_id = _user_row(db, "tip")
    session_db_execute_write(db, lambda conn: conn.execute("DELETE FROM messages WHERE id = ?", (row_id,)))
    assert lineage_stamp(db, "root") != before
    db.close()


def test_a_dropped_trigger_reinstalls_under_a_new_epoch(tmp_path):
    """A table rebuild drops triggers; writes in the gap are invisible, so no old stamp may match."""
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    before = lineage_stamp(db, "root")
    session_db_execute_write(db, lambda conn: conn.execute(f"DROP TRIGGER {TRIGGER_NAMES[1]}"))
    session_store(db).messages.set_user_message_content("tip", _user_row(db, "tip"), "edited while unwatched")
    after = lineage_stamp(db, "root")
    assert after.epoch != before.epoch
    names = {r[0] for r in session_db_read_all(db, "SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    assert set(TRIGGER_NAMES) <= names
    db.close()


def test_a_read_only_store_without_the_schema_has_no_stamp(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    db.close()
    reader = open_test_store(tmp_path / "state.db", read_only=True)
    assert lineage_stamp(reader, "root") is None
    reader.close()


def test_a_store_without_the_native_readers_has_no_stamp():
    assert lineage_stamp(object(), "root") is None


def test_every_messages_column_is_classified(tmp_path):
    """Read from the live schema: a column upstream adds must be classified before the stamp trusts it."""
    from agent_runtime.chats import DERIVED_COLUMNS, PAYLOAD_COLUMNS

    db = open_test_store(tmp_path / "state.db")
    columns = {row[1] for row in session_db_read_all(db, "PRAGMA table_info(messages)")}
    db.close()
    assert columns == set(PAYLOAD_COLUMNS) | set(DERIVED_COLUMNS)
    assert not set(PAYLOAD_COLUMNS) & set(DERIVED_COLUMNS)


def test_a_derived_only_update_does_not_move_the_stamp(tmp_path):
    """The write-budget skip, positive-controlled: the same row's payload write does move it."""
    db = open_test_store(tmp_path / "state.db")
    _chain(db)
    before = lineage_stamp(db, "root")
    row_id = _user_row(db, "tip")
    session_db_execute_write(db, lambda conn: conn.execute("UPDATE messages SET display_order = 999 WHERE id = ?", (row_id,)))
    assert lineage_stamp(db, "root") == before
    session_db_execute_write(db, lambda conn: conn.execute(
        "UPDATE messages SET display_order = 998, content = 'x' WHERE id = ?", (row_id,)))
    assert lineage_stamp(db, "root") != before
    db.close()
