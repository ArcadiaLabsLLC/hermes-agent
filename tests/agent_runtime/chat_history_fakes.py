"""Stand-in chat stores over plain rows, for the readers of a chat's history and of the chat list."""

from tests._downstream.state_db_scope import list_entries, message_repository, session_record


class FakeSessionDB:
    def __init__(self, messages):
        self._messages = messages

    @property
    def messages(self):
        return message_repository(self._rows_for)

    def _rows_for(self, session_id):
        return list(self._messages)


class FakeHistorySessionDB(FakeSessionDB):
    def __init__(self, sessions, messages=None):
        super().__init__(messages or [])
        self._sessions = list(sessions)

    @property
    def sessions(self):
        return self

    def list_sessions(self, query, window):
        rows = self._ordered_rows(query)
        return list_entries(rows[window.offset:][:window.limit])

    def _ordered_rows(self, query):
        source = query.sources[0] if query.sources else None
        exclude_sources = set(query.exclude_sources or [])
        rows = list(self._sessions)
        if source is not None:
            rows = [row for row in rows if row.get("source") == source]
        if exclude_sources:
            rows = [row for row in rows if row.get("source") not in exclude_sources]
        return rows

    def get(self, session_id):
        return session_record(self._row(session_id))

    def _row(self, session_id):
        for row in self._sessions:
            if row.get("id") == session_id:
                return dict(row)
        return None
