"""One authorized run projection across workspaces, including exact end-of-page cases."""
from contextlib import closing
from types import SimpleNamespace

import pytest

from tests.agent_runtime.discussion_principal import call as execute_discussion
from agent_runtime.discussions import DefinitionError, DiscussionError, DiscussionService
from tests.agent_runtime.test_discussion_runtime import ExecutionContext
from tests.agent_runtime.test_native_discussion_room import spec


def test_account_pages_are_stable_scoped_and_batched(tmp_path, monkeypatch):
    context = ExecutionContext(tmp_path)
    service = DiscussionService(context)
    owner, other = "a"*64, "b"*64
    visible = {"ws": SimpleNamespace(name="One"), "second": SimpleNamespace(name="Two")}
    queries = []
    connect = service.runs.connect

    def traced():
        conn = connect()
        conn.set_trace_callback(queries.append)
        return conn

    def workspaces(scope, *, workspace_id):
        return {k: v for k, v in visible.items() if workspace_id in (None, k)}

    def insert(key, ws="ws", account=owner, created=100):
        run = service.runs.begin_room(ws, spec(), key=key, topic=key, actor_id="operator", client_scope=account,
                                      resolve=lambda ref, _: context.resolve_room(ref, "ws"))
        with closing(connect()) as conn, conn:
            conn.execute("UPDATE mc_discussion_runs SET created_at=? WHERE run_id=?", (created, run["run_id"]))
        return run["run_id"]

    def page(**params):
        return execute_discussion(service, "run.list", {"client_scope": owner, "limit": 2, **params},
                                  actor_id="operator")

    try:
        monkeypatch.setattr(context, "authorized_workspaces", workspaces)
        monkeypatch.setattr(service.runs, "connect", traced)
        expected = sorted([insert("one"), insert("two", "second"), insert("three"), insert("four", "second")],
                          reverse=True)
        insert("private", account=other, created=101)
        insert("hidden", ws="removed", created=102)
        queries.clear()
        first = page()
        assert len([q for q in queries if "FROM mc_discussion_runs" in q]) == 1
        assert all(set(row) == {"workspace_id", "workspace_name", "table_id", "run_id", "topic",
                                "created_at", "phase", "revision", "latest_seq", "name"} for row in first["runs"])
        assert all(row["latest_seq"] is None for row in first["runs"])
        # MUTATION: read only ``$.table.spec.name`` and a room's row has no name.
        assert {row["name"] for row in first["runs"]} == {spec().name}
        insert("backdated", created=1)
        cursor = first["next_cursor"]
        second = page(after=cursor)
        assert [row["run_id"] for row in first["runs"]+second["runs"]] == expected
        assert second["next_cursor"] is None
        assert all(row["workspace_name"] == "Two" for row in page(workspace_id="second")["runs"])
        for args in ({"after": "!" + cursor}, {"after": cursor, "client_scope": other},
                     {"after": cursor, "workspace_id": "ws"}):
            with pytest.raises(DefinitionError, match="invalid_cursor"):
                page(**args)
        visible.pop("second")
        with pytest.raises(DefinitionError, match="invalid_cursor"):
            page(after=cursor)
        assert page(workspace_id="second")["runs"] == []
        operator = execute_discussion(service, "run.list", {}, actor_id="operator")
        assert {row["topic"] for row in operator["runs"]} == {"one", "three", "backdated", "private"}
        with closing(connect()) as conn, conn:
            conn.execute("UPDATE mc_discussion_runs SET phase='ended'")
        ended = page(limit=10)["runs"]
        assert ended and {(row["phase"], row["name"]) for row in ended} == {("ended", spec().name)}
    finally:
        service.close()
