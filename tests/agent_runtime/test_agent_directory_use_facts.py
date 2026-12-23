"""The directory says when each instance was last used and whether it sits in a running group chat.

Rows RT-AGENT-INSTANCE-SAYS-WHEN-IT-WAS-LAST-USED and RT-AGENT-INSTANCE-SAYS-WHEN-IT-SITS-IN-A-RUNNING-GROUP-CHAT:
Eternia reuses an idle instance (newest use first) before it places a new one, and "busy" includes a seat in a
running room between that member's turns. Both facts are derived from their one owner (the session owner's admissions,
the discussion run store), so each test writes the owner's record and reads ``runtime.agent.directory``.
"""
import time
from contextlib import closing

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import get_hermes_head_home, roots
from agent_runtime.store import running_room_seats
from agent_runtime.discussions import DefinitionStore
from agent_runtime.discussions import RoomSpec
from agent_runtime.discussions import RunStore
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.vocabulary import iso_timestamp
from tests.agent_runtime.test_native_discussion_room import spec
from tests.agent_runtime.test_discussion_runtime import command, engine, settled, wait_until
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.agent_runtime.placed_agent import qa_persona, placed_agent, PERSONA  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(90)


def directory():
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "d", "method": "runtime.agent.directory", "params": {}})
    return {row["instance_id"]: row for row in reply["result"]["agents"]}


def instances():
    """The fixture's placement and a second instance of the same agent (the directory mints no hidden copy)."""
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    placed = next(row.id for row in PersonaInstanceStore().list_all())
    return placed, mint_placed_instance(PERSONA, placement="second").id


def test_last_used_is_the_newest_turn_start_on_that_instance(placed_agent, recorded_owner):  # noqa: F811
    """Mutation (run, red): the oldest turn of a chat (``MIN(seq)`` in ``_LAST_TURNS``) -> the second-turn assert reds."""
    ensure_install_identity(roots.store_root())
    placed, canonical = instances()
    assert {row["last_used_at"] for row in directory().values()} == {None}
    with closing(chat_store()) as db:
        for instance_id in (placed, canonical):
            stored_chat(db, "chat-" + instance_id, PERSONA, persona_instance_id=instance_id)

    def turn(instance_id, key, since):
        recorded_owner.start("chat-" + instance_id, submission_id=key, since=since)
        recorded_owner.end("chat-" + instance_id)
        return directory()[instance_id]["last_used_at"]

    now = time.time()
    assert turn(placed, "cm-1", now - 60) == iso_timestamp(now - 60)
    assert directory()[canonical]["last_used_at"] is None
    assert turn(placed, "cm-2", now - 30) == iso_timestamp(now - 30)
    turn(canonical, "cm-3", now)
    assert directory()[placed]["last_used_at"] == iso_timestamp(now - 30)


def test_seated_instances_follow_a_room_from_open_to_end(engine):
    """Mutations (run, red): drop the run-phase rule from ``running_room_seats`` (``WHERE 1=1``) -> the after-end
    assert reds; void the ``install_id`` match (``OR 1``) -> the other-install assert reds."""
    service, _context = engine
    room = service.begin_room("ws", spec(), client_scope="a"*64, key="room", topic="Review", actor_id="operator")
    wait_until(lambda: settled(service, room))
    assert service.runs.get(room["run_id"])["phase"] == "open"
    home = service.db_path.parent
    assert running_room_seats("install_A", home=home) == {"personainst_0", "personainst_1"}
    assert running_room_seats("install_B", home=home) == frozenset()
    command(service, room, "end")
    wait_until(lambda: service.view("ws", room["run_id"])["run"]["phase"] == "ended")
    assert running_room_seats("install_A", home=home) == frozenset()


def test_directory_says_seated_only_while_the_room_runs(placed_agent):
    """Mutations (run, red): ``False`` instead of ``None`` with no discussion store -> the first assert reds; every
    instance seated -> the canonical assert reds; the RPC door passes no ``seated`` -> the seated assert reds;
    drop the run-phase rule -> the after-end assert reds."""
    install_id = ensure_install_identity(roots.store_root()).install_id
    placed, canonical = instances()
    assert {row["in_running_group_chat"] for row in directory().values()} == {None}
    runs = RunStore(DefinitionStore(get_hermes_head_home() / "state.db"))
    with closing(runs.connect()):
        pass  # the store exists now, with no room: nobody is seated
    assert {row["in_running_group_chat"] for row in directory().values()} == {False}
    other = "personainst_elsewhere"
    room = RoomSpec.parse({"name": "Review", "settings": spec().settings.to_dict(), "participants": [
        {"install_id": install_id, "instance_id": placed}, {"install_id": install_id, "instance_id": other}]})
    run = runs.begin_room("ws", room, client_scope="a"*64, key="room", topic="Review", actor_id="operator", resolve=lambda ref, _ws: {
        "install_id": ref.install_id, "instance_id": ref.instance_id, "persona_id": PERSONA,
        "profile": "default", "display_name": ref.instance_id})
    runs.activate(run["run_id"])
    entries = directory()
    assert entries[placed]["in_running_group_chat"] is True
    assert entries[canonical]["in_running_group_chat"] is False
    with closing(runs.connect()) as conn, conn:
        conn.execute("UPDATE mc_discussion_runs SET phase='ended' WHERE run_id=?", (run["run_id"],))
    assert directory()[placed]["in_running_group_chat"] is False
