"""The suggestion context's read-only turn-lease probe (moved out of upstream's
``hermes_state_compression`` into ``agent_runtime/chats/sessions/persona_chat_history/suggestion_context.py``)."""

from __future__ import annotations

from persistence.conversation.sessions import NewSession

from contextlib import closing

from agent_runtime.chats.sessions.persona_chat_history.suggestion_context import _session_turn_is_active
from tests._downstream.state_db_scope import open_test_store


def test_the_probe_reads_a_live_lease_and_never_claims_one(tmp_path):
    with closing(open_test_store(db_path=tmp_path / "state.db")) as db:
        db.sessions.create(NewSession(session_id="s1", source="cli"))
        assert _session_turn_is_active(db, "s1") is False
        assert db.coordination.try_acquire_turn_lease(session_id="s1", holder="holder-a", ttl_seconds=60)
        assert _session_turn_is_active(db, "s1") is True
        db.coordination.release_turn_lease(session_id="s1", holder="holder-a")
        assert _session_turn_is_active(db, "s1") is False
        # Probing claimed nothing: another holder still acquires at once.
        assert db.coordination.try_acquire_turn_lease(session_id="s1", holder="holder-b", ttl_seconds=60)


def test_an_expired_lease_is_not_active(tmp_path):
    with closing(open_test_store(db_path=tmp_path / "state.db")) as db:
        db.sessions.create(NewSession(session_id="s2", source="cli"))
        assert db.coordination.try_acquire_turn_lease(session_id="s2", holder="holder-a", ttl_seconds=0.1)
        from agent_runtime.upstream_doors import session_db_execute_write, session_turn_lease_key

        session_db_execute_write(db, lambda conn: conn.execute(
            "UPDATE session_turn_leases SET expires_at = 0 WHERE conversation_id = ?", (session_turn_lease_key(db, conn, "s2"),)))
        assert _session_turn_is_active(db, "s2") is False
