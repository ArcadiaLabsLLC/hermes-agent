from contextlib import closing

import pytest

from agent_runtime.discussions import DefinitionError
from agent_runtime.discussions import RoomSpec
from agent_runtime.discussions import DiscussionError
from tests.agent_runtime.test_discussion_definition_store import write_definition
from tests.agent_runtime.test_discussion_definitions import table_value
from tests.agent_runtime.test_discussion_runtime import engine, wait_until, settled, command

pytestmark = pytest.mark.timeout(90)


def spec(count=2):
    config = table_value(count)["configuration"]
    return RoomSpec.parse({"name": "Review", "participants": config["participants"], "settings": config["settings"]})


def test_independent_rooms_share_instances_without_claiming_table_occupancy(engine):
    service, context = engine
    room = service.begin_room("ws", spec(), client_scope="a"*64, key="room", topic="Review", actor_id="operator")
    assert room["table_id"] is None
    assert "table" not in room["initial"]
    view = wait_until(lambda: settled(service, room))
    assert len(context.calls) == 2
    assert len({call.session_id for call in context.calls}) == 2
    assert len([row for row in view["log"]["events"] if row["kind"] == "message.member"]) == 2
    assert service.begin_room("ws", spec(), client_scope="a"*64, key="room", topic="Review", actor_id="operator")["run_id"] == room["run_id"]
    with closing(service.runs.connect()) as db:
        assert db.execute("SELECT COUNT(*) FROM mc_discussion_table_claims").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM mc_discussion_instance_claims").fetchone()[0] == 0
    second = service.begin_room("ws", spec(), client_scope="a"*64, key="second", topic="Another review", actor_id="operator")
    wait_until(lambda: settled(service, second))
    table = write_definition(service.definitions, 'table', 'save', 'ws', 'real-table', expect_revision=0, spec=table_value())
    table_run = service.begin("ws", "real-table", expect_revision=table.revision, key="table", topic="Other", actor_id="operator", client_scope="a"*64)
    wait_until(lambda: settled(service, table_run))
    assert len(context.calls) == 6
    assert len({call.session_id for call in context.calls}) == 6
    command(service, room, "end")
    wait_until(lambda: service.view("ws", room["run_id"])["run"]["phase"] == "ended")
    assert service.runs.get(second["run_id"])["phase"] == "open"
    with closing(service.runs.connect()) as db:
        claims = db.execute("SELECT DISTINCT run_id FROM mc_discussion_instance_claims").fetchall()
        assert [row[0] for row in claims] == [table_run["run_id"]]
    write_definition(service.definitions, 'table', 'save', 'ws', 'another-table', expect_revision=0, spec=table_value())
    with pytest.raises(DiscussionError, match="instance busy"):
        service.begin("ws", "another-table", expect_revision=1, key="occupied", topic="Other", actor_id="operator", client_scope="a"*64)


def test_nonspatial_limit_and_idempotency_conflicts_are_not_silent_edits(engine):
    service, _ = engine
    for count in (1, 10):
        with pytest.raises(DefinitionError):
            spec(count)
    run = service.begin_room("ws", spec(9), client_scope="a"*64, key="nine", topic="Review", actor_id="operator")
    with pytest.raises(DiscussionError, match="idempotency conflict"):
        service.begin_room("ws", spec(8), client_scope="a"*64, key="nine", topic="Review", actor_id="operator")
    view = wait_until(lambda: settled(service, run))
    assert len(view["members"]) == 9


def test_unavailable_room_member_does_not_block_other_members(engine, monkeypatch):
    service, context = engine
    resolve = context.resolve

    def unavailable(ref, workspace_id, *, require_placement=True, require_ready=True, visible=None):
        if ref.instance_id == "personainst_0" and require_ready:
            raise DiscussionError("profile_unavailable")
        return resolve(ref, workspace_id)

    monkeypatch.setattr(context, "resolve", unavailable)
    room = service.begin_room("ws", spec(), client_scope="a"*64, key="partial", topic="Review", actor_id="operator")
    view = wait_until(lambda: settled(service, room))
    assert view["run"]["phase"] == "open"
    assert len(context.calls) == 1
    assert context.calls[0].persona_instance_id == "personainst_1"
    assert len([event for event in view["log"]["events"] if event["kind"] == "message.member"]) == 1
    attempts = service.attempts.rows(room["run_id"])
    assert {row["receipt"]["status"] for row in attempts} == {"settled", "failed"}


def test_a_store_written_before_schema_four_refuses_instead_of_upgrading(engine):
    """No upgrade path is kept: an older discussion store refuses to open. Mutation: accept version 3 in
    ``run_schema``'s ``versioned_schema`` (or restore the v1-3 ladder) and the list reads instead of refusing."""
    service, _context = engine
    with closing(service.runs.connect()) as db, db:
        db.execute("UPDATE mc_discussion_runs_schema SET version=3")
    with pytest.raises(DiscussionError) as refused:
        service.runs.owned()
    assert refused.value.reason == "unsupported_run_schema"


def test_seated_moderator_is_bound_by_exact_instance(engine):
    service, _ = engine
    room = spec().to_dict()
    room["settings"]["moderator"] = room["participants"][1]
    run = service.begin_room("ws", RoomSpec.parse(room), client_scope="a"*64, key="roles", topic="", actor_id="operator")
    wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "open")
    members = service.view("ws", run["run_id"])["members"]
    assert [(m["seat"], m["role"]) for m in members] == [(0, "participant"), (1, "moderator")]
