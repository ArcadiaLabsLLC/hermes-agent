"""A saved profile group runs nothing: the retired path's rooms refuse work and their unsettled turns read failed.

A profile group is retired with the profile-scoped conversation path
(RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT), so a group here is SAVED data — its run,
members and room seeded as the retired path left them (``legacy_conversation_seed``). It is no longer
adopted into an agent room (no-legacy rule).
"""
from types import SimpleNamespace

import pytest

from agent_runtime.discussions.native_context import NativeContext
from agent_runtime.discussions.rpc import execute
from agent_runtime.discussions.run_values import DiscussionError, discussion_run_id
from agent_runtime.discussions.service import DiscussionService
from agent_runtime.devices.gateway_identity import ensure_install_identity
from gateway import hosted_rooms as rooms
from hermes_constants import get_hermes_home
from tests.agent_runtime.legacy_conversation_seed import seed_group
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.agent_runtime.test_discussion_runtime import room_timings

pytestmark = pytest.mark.timeout(90)

OWNER = "a" * 64
WORKSPACE = "ws_retired_group"


@pytest.fixture
def retired(isolate_agent_runtime_root, tmp_path, monkeypatch):
    root, home = isolate_agent_runtime_root, get_hermes_home()
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    monkeypatch.setenv("HERMES_PROFILE", "default")
    seed_workspace_record(WORKSPACE)
    install = ensure_install_identity(root).install_id
    native_calls = []

    def model(args):
        native_calls.append(args)
        return 0

    context = NativeContext(root, home, install, invoke=model)
    a = SimpleNamespace(context=context, home=home, install=install, native_calls=native_calls, cwd=str(tmp_path),
                        run=None, service=DiscussionService(context, **room_timings()))
    a.service.start()
    yield a
    a.service.close()


def saved_group(a, *, phase="paused", key="legacy"):
    """A profile group as the retired path left it: run + members and its room."""
    run_id = discussion_run_id(WORKSPACE, key)
    seed_group(a.service.db_path, install=a.install, run_id=run_id, workspace_id=WORKSPACE,
        actor="operator", client=OWNER, cwd=a.cwd, phase=phase,
        members=[(p, a.home / "profiles" / p, p) for p in ("a", "b")])
    rooms.create_room(a.service.store, placement=a.service.state.placement, room_id=run_id, name="Saved group",
        members=a.service.state.roster(a.service.runs.members(run_id)), authority_gateway_id=a.install)
    a.run = a.service.runs.get(run_id)
    return a.run


def command(a, operation, key, **fields):
    return execute(a.service, "run." + operation, {"client_scope": OWNER, "workspace_id": a.run["workspace_id"],
        "run_id": a.run["run_id"], "expect_revision": a.service.runs.get(a.run["run_id"])["revision"],
        "idempotency_key": key, **fields}, actor_id="operator")


def test_a_saved_group_runs_nothing_and_refuses_a_send(retired):
    """Mutation: drop the legacy-group check in ``DiscussionService.command`` -> red (the send is admitted)."""
    a = retired
    saved_group(a, phase="paused")
    with pytest.raises(DiscussionError, match="profile group retired"):
        command(a, "send", "late", message="Run this on the old path")
    assert a.service.runs.get(a.run["run_id"])["phase"] == "paused"
    assert not a.service.runs.pending(a.run["run_id"]) and not a.native_calls


def test_a_retired_groups_unsettled_turn_reads_failed(retired):
    """A turn the retired path left running can never settle: it reads failed ``profile_group_retired``,
    a view folding it in memory and a decision writing it. Mutation: ``RetiredGroupTurns.recover`` returns the
    row unchanged -> red (the turn stays running and the room can never pause)."""
    a = retired
    run = saved_group(a, phase="paused")
    member = a.service.runs.members(run["run_id"])[0]
    attempts = a.service.attempts
    row = attempts.begin(run["run_id"], "task-1", 1, member, "Original request")
    attempts.update(row, stage="running")
    row = attempts.get(run["run_id"], "task-1", 1)
    turns = a.service.executions.for_run(run).turns
    viewed = turns.recover(row, fresh=True, record=False)
    assert viewed["stage"] == "terminal" and viewed["receipt"]["error"] == "profile_group_retired"
    assert attempts.get(run["run_id"], "task-1", 1)["stage"] == "running"  # a view writes nothing
    recorded = turns.recover(row)
    assert recorded["stage"] == "terminal" and recorded["receipt"]["status"] == "failed"
    assert attempts.get(run["run_id"], "task-1", 1)["stage"] == "terminal"
    assert not turns.is_live(recorded) and turns.execution_absent(recorded)
