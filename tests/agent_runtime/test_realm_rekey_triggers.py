"""When an owed realm re-key runs and what makes it wait (``agent_runtime.realm_rekey.realm_rekey_triggers``,
RT-REKEY-RUNS-WHEN-IDLE-AND-AT-START; plan ``docs/agent-runtime-harness/planned/rejoin-fresh-realm-2026-11-12.md`` §5).

The realm is the census test's: real stores, a bare team repository, a real leave, a local-era sync. The busy
facts are the real ones (a chat's turn on the session owner, a Work run waiting there, the workspace-writer lock, a rename the
OS refuses); a second serve is stood in at the one function that lists them. Killing mutations
are named per test."""
import threading
import time
from contextlib import closing
from pathlib import Path

import pytest

pytestmark = pytest.mark.usefixtures("serve_liveness_bound", "recorded_owner")

from agent_runtime.realm_rekey import realm_rekey_triggers as triggers
from agent_runtime.store import workspace_writer_lock
from agent_runtime.realm_kit import RekeyState, read_rekey_journal
from agent_runtime.realm_rekey import owe_rekey
from agent_runtime.realm_rekey.realm_rekey_triggers import RekeyBusy
from agent_runtime.realm_rekey import RekeyTrigger
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.store import RealmStore, WorkspaceStore
from agent_runtime.work import RowRef
from agent_runtime.work.boards.work_store.executor import WORKSPACE_ORIGIN_KEY, Assignment
from agent_runtime.work.boards.work_store.models import Brief
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.agent_runtime.test_realm_rekey_census import HELPER, _left_realm, replying
from tests.agent_runtime.work_engine_support import LendingExecutor


def _state(realm_id: str) -> str:
    return read_rekey_journal(realm_id)["state"]


def _work_run(work: LendingExecutor, workspace_id: str) -> Assignment:
    """A Work run of the workspace, sent and not begun."""
    row = Assignment((RowRef("brain", "queue.md", "ROW-1"),), f"inst-{workspace_id}", Brief("Row", "Row"), f"req_{workspace_id}")
    work.start_from(row, {WORKSPACE_ORIGIN_KEY: workspace_id})
    return row


def test_an_owed_rekey_waits_for_a_turn_a_work_run_and_another_serve_then_runs(tmp_path, monkeypatch, recorded_owner):  # noqa: F811
    """Mutations: drop ``_a_turn_is_running`` from BUSY_FACTS -> the re-key runs under a chat's turn, red;
    read Work runs of every workspace (drop ``record.workspace_id in workspaces``) -> the neighbour's run holds
    this realm, red; drop the
    ``os.getpid()`` exclusion -> a serve waits on itself, red; drop the non-blocking take of the
    workspace-writer lock -> the re-key runs while a restore holds it, red."""
    realm, first, _second, _head = _left_realm(tmp_path)
    owe_rekey(realm.id, reason="membership_left")
    assert triggers.pending_rekeys() == [realm.id]

    with replying():
        assert [(a.realm_id, a.busy) for a in triggers.run_owed_rekeys(RekeyTrigger.IDLE)] == [(realm.id, RekeyBusy.TURN)]
    assert _state(realm.id) == RekeyState.OWED.value

    neighbour = WorkspaceStore().get("ws_shared_2")
    work = LendingExecutor()
    work.owner = recorded_owner
    theirs = _work_run(work, neighbour.id)
    assert triggers.busy_fact(read_rekey_journal(realm.id)["map"]) is None  # another realm's run, and no run of ours
    mine = _work_run(work, first.id)
    assert triggers.try_rekey(realm.id).busy is RekeyBusy.WORK_RUN
    work.settle(mine)
    work.settle(theirs)

    from agent_runtime.install_roots import CLASSIFICATION_LIVE, CLASSIFICATION_UNKNOWN
    import agent_runtime.install_roots.serve_listing as listing

    import os

    serves = [{"pid": os.getpid(), "classification": CLASSIFICATION_LIVE}]
    monkeypatch.setattr(listing, "list_serve_instances", lambda _root, **_k: serves)
    assert triggers.busy_fact(read_rekey_journal(realm.id)["map"]) is None  # this process is the serve
    serves.append({"pid": os.getpid() + 1, "classification": CLASSIFICATION_UNKNOWN})
    attempt = triggers.try_rekey(realm.id)
    assert attempt.busy is RekeyBusy.SERVE
    assert attempt.refusal_details() == {"realm_id": realm.id, "running": "serve", "retry_after_ms": 5000}
    serves.pop()

    held, release = threading.Event(), threading.Event()

    def _restore() -> None:  # an operator checkpoint restore: holds the workspace-writer lock from its thread
        with workspace_writer_lock():
            held.set()
            release.wait(10)

    writer = threading.Thread(target=_restore)
    writer.start()
    assert held.wait(10)
    try:
        assert triggers.try_rekey(realm.id).busy is RekeyBusy.TURN
    finally:
        release.set()
        writer.join(10)
    assert _state(realm.id) == RekeyState.OWED.value  # nothing above moved anything

    [done] = triggers.run_owed_rekeys(RekeyTrigger.IDLE)
    assert done.done and done.busy is None and triggers.pending_rekeys() == []
    assert RealmStore().get(done.journal["map"]["realm_new"]).name == "Team"
    assert triggers.run_owed_rekeys(RekeyTrigger.IDLE) == []


def test_a_rename_the_os_refuses_names_its_step_and_the_next_trigger_finishes(tmp_path, monkeypatch):
    """Mutations: let the ``OSError`` escape ``try_rekey`` -> ``run_owed_rekeys`` reports nothing, red; drop the
    ``blocked`` write in ``rekey_realm`` -> no step is named, red; clear ``blocked`` never -> the done journal
    still names a blocked step, red."""
    realm, _first, _second, _head = _left_realm(tmp_path)
    owe_rekey(realm.id, reason="membership_left")
    real = Path.rename

    def refused(self, target):
        if "office" in self.parts:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", refused)
    [attempt] = triggers.run_owed_rekeys(RekeyTrigger.IDLE)
    assert attempt.busy is RekeyBusy.RENAME_BLOCKED and not attempt.done
    assert attempt.journal["state"] == RekeyState.RUNNING.value
    assert attempt.journal["blocked"] == {"step": "rename", "error": "PermissionError"}
    assert attempt.refusal_details() == {
        "realm_id": realm.id, "running": "rename_blocked", "retry_after_ms": 15000, "blocked_step": "rename"}
    with pytest.raises(RealmSyncError) as refusal:
        triggers.finish_rekey_or_refuse(realm.id)
    assert (refusal.value.code, refusal.value.retryable) == ("realm_busy", True)
    assert refusal.value.safe_details["running"] == "rename_blocked"

    monkeypatch.setattr(Path, "rename", real)
    journal = triggers.finish_rekey_or_refuse(realm.id)
    assert (journal["state"], journal["blocked"], journal["leftover"]) == (RekeyState.DONE.value, None, [])
    assert triggers.finish_rekey_or_refuse(realm.id) == journal  # done: answered, not run again
    assert triggers.finish_rekey_or_refuse("realm_never_left") is None


def test_a_lens_database_held_by_its_poller_holds_the_rekey_and_no_watch_keeps_the_old_workspace(tmp_path, monkeypatch):
    """Mutation: swallow every ``sqlite3.Error`` in ``_rekey_lens`` again -> the re-key turns ``done`` with the
    watch still on the old workspace id, red."""
    import sqlite3

    from agent_runtime.realm_rekey import realm_rekey_outside
    from agent_runtime.lens.store import LensStore
    from agent_runtime.lens.store_values import default_path
    from tests.agent_runtime.lens.test_lens_contracts import _manifest

    realm, first, _second, _head = _left_realm(tmp_path)
    LensStore().create(_manifest(), workspace_id=first.id)
    owed = owe_rekey(realm.id, reason="membership_left")
    monkeypatch.setattr(realm_rekey_outside, "LENS_WAIT_SECONDS", 0.2)
    poller = sqlite3.connect(default_path(), isolation_level=None)
    poller.execute("BEGIN EXCLUSIVE")
    try:
        attempt = triggers.try_rekey(realm.id)
    finally:
        poller.execute("ROLLBACK")
        poller.close()
    assert attempt.busy is RekeyBusy.RENAME_BLOCKED and attempt.journal["blocked"] == {"step": "outside", "error": "PermissionError"}
    assert triggers.try_rekey(realm.id).done
    assert [row["workspace_id"] for row in LensStore().monitors()] == [owed["map"]["workspaces"][first.id]]


def test_an_agent_with_a_live_run_holds_the_rekey_as_a_turn(tmp_path, monkeypatch):
    """Mutation: raise the untyped ``RuntimeError`` in ``step_agents`` again -> it escapes ``try_rekey``, red."""
    from agent_runtime.agents import PersonaInstanceStore

    realm, _first, _second, _head = _left_realm(tmp_path)
    owe_rekey(realm.id, reason="membership_left")
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(PersonaInstanceStore, "turn_in_flight", lambda self, instance: instance.id == HELPER)
        attempt = triggers.try_rekey(realm.id)
        assert attempt.busy is RekeyBusy.TURN and attempt.journal["blocked"] == {"step": "agents", "error": "RekeyAgentBusy"}
    assert triggers.try_rekey(realm.id).done


def test_an_argv_child_with_no_serve_probe_never_rekeys_and_waits_for_the_serve(tmp_path):
    """An argv child the entry bound no probe for leaves the re-key to the serve. Mutation: answer the unbound
    ``serve`` fact False -> the re-key runs here, red."""
    realm, _first, _second, _head = _left_realm(tmp_path)
    owe_rekey(realm.id, reason="membership_left")
    triggers.set_serve_liveness(None)

    assert triggers.try_rekey(realm.id).busy is RekeyBusy.SERVE
    assert _state(realm.id) == RekeyState.OWED.value


def test_a_serve_start_runs_the_owed_rekey_before_anything_reads_the_store(tmp_path, monkeypatch):
    """Mutation: drop the ``run_owed_rekeys`` call from ``boot_sweeps.run_boot_sweeps`` -> the realm still
    holds its old id after the boot sweeps, red."""
    from agent_runtime.serve_process.boot_sweeps import run_boot_sweeps

    realm, _first, _second, _head = _left_realm(tmp_path)
    owed = owe_rekey(realm.id, reason="membership_left")
    triggers.set_serve_liveness(None)  # the boot binds it (mutation: drop that bind -> busy ``serve``, red)
    marks: list[str] = []

    run_boot_sweeps(marks.append)

    assert _state(realm.id) == RekeyState.DONE.value
    held = {item.id for item in RealmStore().list_all(include_archived=True)}
    assert owed["map"]["realm_new"] in held and realm.id not in held
    assert "realm_rekey_ms" in marks


def test_the_serve_runs_it_when_its_last_turn_ends(tmp_path):
    """The old engine's own turn, which goes with it. Mutation: drop ``register_turn_idle_listener`` -> nothing runs
    when the turn ends, red."""
    from agent_runtime.chat_turn import turn_activity

    realm, _first, _second, _head = _left_realm(tmp_path)
    owe_rekey(realm.id, reason="membership_left")
    try:
        triggers.listen_for_idle_rekeys()
        with turn_activity.admitted_turn("turn_1"):
            time.sleep(0.2)
            assert _state(realm.id) == RekeyState.OWED.value
        _wait_done(realm.id)
    finally:
        turn_activity._ACTIVITY.idle_listeners.discard(triggers._on_turn_idle)


@pytest.mark.parametrize("kind", ["chat", "delegation"])  # an agent's turn; a helper that runs on after one
def test_what_ends_on_the_session_owner_lets_it_run_with_no_client_connected(tmp_path, monkeypatch, recorded_owner, kind):
    """Mutation: drop ``retry_owed_rekeys`` from the serve's pass (``queued_turns``) -> nobody tries again, red."""
    from types import SimpleNamespace

    from agent_runtime.chat_turn import start_queued_send_runner, turn_activity
    from agent_runtime.chats import chat_session_db_path
    from agent_runtime.serve_process.queued_turns import queued_turn_runner_policy
    from tests.agent_runtime.chat_seed import chat_store, stored_chat

    home, chat = Path(chat_session_db_path()).parent, "persona_chat_neko"
    with closing(chat_store(home)) as db:
        stored_chat(db, chat, "neko")
    monkeypatch.setitem(triggers.RETRY_AFTER_MS, RekeyBusy.TURN, 200)
    realm, _first, _second, _head = _left_realm(tmp_path)
    owe_rekey(realm.id, reason="membership_left")
    recorded_owner.start(chat, kind=kind)
    stop = threading.Event()
    try:
        triggers.listen_for_idle_rekeys()
        start_queued_send_runner(stop_event=stop, policy=queued_turn_runner_policy(SimpleNamespace()))
        time.sleep(2.5)
        assert _state(realm.id) == RekeyState.OWED.value
        recorded_owner.end(chat)
        _wait_done(realm.id)
    finally:
        stop.set()
        turn_activity._ACTIVITY.idle_listeners.discard(triggers._on_turn_idle)


def _wait_done(realm_id: str) -> None:
    deadline = time.monotonic() + 15
    while _state(realm_id) != RekeyState.DONE.value:
        assert time.monotonic() < deadline, f"{realm_id} was not re-keyed: {read_rekey_journal(realm_id)}"
        time.sleep(0.05)
