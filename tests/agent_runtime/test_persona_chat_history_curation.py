"""Operator-facing curation of the agent's raw working session (audit Stage 2C / S3).

The persona instance binds the agent's *internal* session, whose raw rows are
verbose tick-context prompts and serialized decision dicts. The operator must
see a clean transcript: decision summaries, no internal scaffolding/tool/system
noise. Regression guard for the live-smoke breakage (raw JSON + tick context
leaking into the Agent Console).
"""

from tests._downstream.state_db_scope import message_repository
from tests.agent_runtime.chat_history_fakes import FakeSessionDB

from datetime import datetime, UTC


from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.vocabulary import iso_timestamp


def test_iso_timestamp_normalizes_datetime_values():
    aware = datetime(2026, 6, 22, 21, 0, 2, 500000, tzinfo=UTC)
    naive = datetime(2026, 6, 22, 21, 0, 2, 500000)

    assert iso_timestamp(aware) == "2026-06-22T21:00:02.500000Z"
    assert iso_timestamp(naive) == "2026-06-22T21:00:02.500000Z"


# ── an unread transcript is not an empty chat ───────────────────────────────
#
# ``_safe_curated_messages`` answered a missing SessionDB and a raised read with
# the same ``[], "safe"`` a genuinely empty conversation produces — including a
# redaction verdict over content nobody loaded. Reachable against live SQLite
# under a running serve: lock contention, corruption, schema drift.


class ExplodingSessionDB:
    """A SessionDB whose read raises, the way a locked/corrupt file does."""

    @property
    def messages(self):
        return message_repository(self._rows_for)

    def _rows_for(self, session_id):
        raise RuntimeError("database is locked")

    def resolve_resume_session_id(self, session_id):
        return session_id


def test_snapshot_chat_row_marks_an_unread_tail_instead_of_certifying_it_safe():
    from agent_runtime.chats.sessions.persona_chat_history.history_rows import chat_history_row

    instance = PersonaInstance(
        id="personainst_dev",
        persona_id="dev",
        role="dev",
        display_name="Dev",
        runtime_root="",
        mode="chat",
    )
    row = chat_history_row(
        {"title": "Dev chat", "preview": "hi"},
        persona_id=instance.persona_id,
        instance_id=instance.id,
        session_id="persona_chat_dev",
        session_db=ExplodingSessionDB(),
    )

    assert row["messages"] == []
    assert row["messages_unavailable"]["error_kind"] == "session_db_read_failed"
    # The fold used to certify the whole row "safe" off an unread tail.
    assert row["redaction_status"] == "unknown"


def test_snapshot_chat_row_omits_the_marker_when_the_tail_was_read():
    from agent_runtime.chats.sessions.persona_chat_history.history_rows import chat_history_row

    instance = PersonaInstance(
        id="personainst_dev",
        persona_id="dev",
        role="dev",
        display_name="Dev",
        runtime_root="",
        mode="chat",
    )
    db = FakeSessionDB(
        [{"id": "m1", "role": "user", "content": "hello", "created_at": "2026-08-09T00:00:00Z"}]
    )

    row = chat_history_row(
        {"title": "Dev chat", "preview": "hi"},
        persona_id=instance.persona_id,
        instance_id=instance.id,
        session_id="persona_chat_dev",
        session_db=db,
    )

    assert "messages_unavailable" not in row
    assert row["redaction_status"] == "safe"


def test_iso_timestamp_reads_every_input_type_it_accepts():
    """Positive control for the type ladder lane R2's CHANGE turns into a
    ``singledispatch`` table (ruling Q6): one case per registered type, the
    epoch-milliseconds tolerance on both numeric arms and the numeric string,
    and the refusals."""

    seconds = 1782162002.5
    expected = "2026-06-22T21:00:02.500000Z"
    assert iso_timestamp(seconds) == expected
    assert iso_timestamp(int(seconds)) == "2026-06-22T21:00:02.000000Z"
    assert iso_timestamp(seconds * 1000) == expected
    assert iso_timestamp(int(seconds) * 1000) == "2026-06-22T21:00:02.000000Z"
    assert iso_timestamp(str(seconds)) == expected
    assert iso_timestamp(" 2026-06-22T21:00:02.5+00:00 ") == expected
    assert iso_timestamp("2026-06-22T21:00:02.5") == expected
    assert iso_timestamp(True) is None
    assert iso_timestamp("") is None
    assert iso_timestamp("not a time") is None
    assert iso_timestamp(1e300) is None
    assert iso_timestamp(object()) is None
