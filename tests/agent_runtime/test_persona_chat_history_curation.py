"""Operator-facing curation of the agent's raw working session (audit Stage 2C / S3).

The persona instance binds the agent's *internal* session, whose raw rows are
verbose tick-context prompts and serialized decision dicts. The operator must
see a clean transcript: decision summaries, no internal scaffolding/tool/system
noise. Regression guard for the live-smoke breakage (raw JSON + tick context
leaking into the Agent Console).
"""

from tests._downstream.state_db_scope import message_repository

from datetime import datetime, UTC


from agent_runtime.vocabulary import iso_timestamp


def test_iso_timestamp_normalizes_datetime_values():
    aware = datetime(2026, 6, 22, 21, 0, 2, 500000, tzinfo=UTC)
    naive = datetime(2026, 6, 22, 21, 0, 2, 500000)

    assert iso_timestamp(aware) == "2026-06-22T21:00:02.500000Z"
    assert iso_timestamp(naive) == "2026-06-22T21:00:02.500000Z"


class ExplodingSessionDB:
    """A SessionDB whose read raises, the way a locked/corrupt file does."""

    @property
    def messages(self):
        return message_repository(self._rows_for)

    def _rows_for(self, session_id):
        raise RuntimeError("database is locked")

    def resolve_resume_session_id(self, session_id):
        return session_id


def test_a_chat_that_does_not_read_is_not_said_to_be_empty():
    from agent_runtime.chat_history.history_rows import chat_history_row

    row = chat_history_row({"title": "Dev chat"}, persona_id="dev", instance_id="personainst_dev",
                           session_id="persona_chat_dev", session_db=ExplodingSessionDB())

    assert (row["redaction_status"], "visible_message_count" in row) == ("unknown", False)
    assert row["last_message_preview"] == "This chat's messages could not be read."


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
