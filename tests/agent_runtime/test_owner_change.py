"""Which running session owner an attach takes, replaces or refuses. The owner here is what the control socket and the
process table say of it; the live runs with real owners are in the landing notes."""

from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.serve.lifecycle import owner_change
from agent_runtime.serve.lifecycle.owner_change import OwnerRefused, current_owner, stop_session_owner


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """One data root with one owner. Two versions, old (time 1) and new (time 2); ``asked`` counts the stops."""

    from agent_runtime.install_roots import roots
    from hermes_cli import gateway_runtime, version_info

    (tmp_path / "gateway.lock").touch()
    store = tmp_path / "agent-runtime"
    box = SimpleNamespace(root=tmp_path, mine="new", owner="old", instance="i1", switch="1", store=str(store), folder=None,
                          argv=["gateway", "run", "--idle-exit"], cwd=None, engines="", says=None, waiting=[], whole=True,
                          next_whole=True, alive=True, asked=[], now=1000.0)

    def ensure(home, **_how):
        if not box.alive:
            box.alive, box.owner, box.instance = True, box.mine, box.instance + "+"
            box.switch, box.store, box.argv = "1", str(store), ["gateway", "run", "--idle-exit"]
            box.whole = box.next_whole
            box.engines = os.environ.get("HERMES_ENGINE_PACKS", "")
        return box.instance

    def ask(home):
        box.asked.append(box.instance)
        box.alive = bool(box.waiting)
        return {"waiting_on": box.waiting}

    monkeypatch.setattr("gateway.control_socket.query_gateway_control", lambda *a, **k: (
        {"pid": 42, "instance_id": box.instance, "code_sha": box.owner, "eternia_whole": box.whole,
         "eternia_engines": box.says, "eternia_engine_problems": {"vertex": "damaged"},
         "eternia_engines_ran": USES} if box.alive else None))
    monkeypatch.setattr("gateway.control_socket.pause_gateway_for_update", ask)
    monkeypatch.setattr(gateway_runtime, "ensure_gateway_runtime", ensure)
    monkeypatch.setattr(version_info, "installed_commit_sha", lambda: box.mine)
    monkeypatch.setattr("hermes_cli._startup_fast.project_root_str", lambda: box.folder or f"/{box.mine}")
    monkeypatch.setattr(owner_change, "_commit_time", {"old": 1, "new": 2}.get)
    monkeypatch.setattr(owner_change, "_process", lambda pid: (
        box.argv, None if box.engines is None else {"HERMES_SESSION_OWNER_CHATS": box.switch, "HERMES_AGENT_RUNTIME_ROOT":
                  box.store, "HERMES_ENGINE_PACKS": box.engines}, box.cwd))
    monkeypatch.setattr(owner_change, "pid_alive", lambda pid: box.alive)
    monkeypatch.setattr(owner_change, "_LEAVES_WITHIN_S", 0.2)
    monkeypatch.setattr(roots, "store_root", lambda: store)
    monkeypatch.setattr(owner_change, "time", SimpleNamespace(
        time=lambda: box.now, monotonic=__import__("time").monotonic, sleep=lambda s: None))
    return box


@pytest.mark.parametrize("commit", ["old", None])
def test_an_idle_owner_of_an_older_or_unnamed_version_is_replaced(machine, commit):
    machine.owner = commit
    assert current_owner(machine.root) == "i1+" and machine.asked == ["i1"]
    assert current_owner(machine.root) == "i1+" and machine.asked == ["i1"]


def test_a_busy_older_owner_is_asked_to_leave_and_goes_on_answering(machine):
    machine.waiting = ["chat"]
    assert current_owner(machine.root) == "i1" == current_owner(machine.root)
    assert set(machine.asked) == {"i1"}


def test_two_versions_do_not_stop_each_others_owner(machine):
    current_owner(machine.root)
    for mine in ("old", "new", "old", "new"):
        machine.mine, machine.now = mine, machine.now + 3600
        assert current_owner(machine.root) == "i1+"
    assert machine.asked == ["i1"]


def test_two_versions_that_cannot_read_each_other_do_not_take_turns(machine, monkeypatch):
    """Two bundles: neither knows when the other's commit was made, only what was kept beside the owner."""
    current_owner(machine.root)
    monkeypatch.setattr(owner_change, "_commit_time", lambda commit: None)
    machine.mine, machine.now = "other", machine.now + 3600
    assert current_owner(machine.root) == "i1+" and machine.asked == ["i1"]


def test_a_packaged_owner_is_replaced_after_the_app_was_updated(machine, monkeypatch, tmp_path):
    """The packaged app's stamp names no commit, so neither does its owner; its baked file does, updated in place."""
    from hermes_cli import version_info

    machine.mine, machine.owner, machine.folder = None, None, str(tmp_path / "app")
    monkeypatch.setattr(version_info, "installed_commit_sha", lambda: None)
    monkeypatch.setattr(owner_change, "_commit_time", lambda commit: None)
    baked = tmp_path / "app" / ".hermes_build_sha"
    baked.parent.mkdir()
    baked.write_text("a" * 40)
    assert current_owner(machine.root) == "i1+" == current_owner(machine.root)  # an unknown owner, once
    machine.now += 3600
    assert current_owner(machine.root) == "i1+"
    baked.write_text("b" * 40)
    assert current_owner(machine.root) == "i1++" == current_owner(machine.root)
    assert machine.asked == ["i1", "i1+"]


def test_an_owner_from_before_every_chat_ran_there_is_refused_in_words_while_it_works(machine):
    """Killing mutation: attach on `route` too, and an old chat opens on an owner that does not settle it."""
    machine.switch, machine.waiting = None, ["chat"]
    with pytest.raises(OwnerRefused, match="still finishing a reply") as refused:
        current_owner(machine.root)
    assert refused.value.reason == "owner_finishing"
    machine.waiting = []
    assert current_owner(machine.root) == "i1+"


def test_an_owner_that_started_in_part_is_not_attached_to(machine):
    machine.owner, machine.whole = "new", False
    assert current_owner(machine.root) == "i1+" and machine.asked == ["i1"]


def test_a_new_owner_that_starts_in_part_is_refused_with_the_reason_and_the_next_attach_starts_another(machine):
    machine.alive, machine.next_whole = False, False
    (machine.root / "logs").mkdir()
    (machine.root / "logs" / "agent.log").write_text("Failed to load plugin 'eternia-harness': no such file\n")
    with pytest.raises(OwnerRefused, match="without a part of Eternia.*no such file") as refused:
        current_owner(machine.root)
    assert refused.value.reason == "owner_in_part" and machine.asked == ["i1+"]
    machine.next_whole = True
    assert current_owner(machine.root) == "i1++"


def test_an_owner_of_another_data_folder_is_replaced(machine):
    machine.owner, machine.store = "new", "/somewhere/else"
    assert current_owner(machine.root) == "i1+"


@pytest.mark.parametrize("mine", ["new", "old"])
def test_an_owner_of_this_version_or_a_newer_one_needs_no_variable(machine, mine):
    """Killing mutation: ask for the variable whatever the version, and one started by hand is replaced or refused."""
    machine.mine, machine.owner, machine.switch = mine, "new", None
    assert current_owner(machine.root) == "i1" and machine.asked == []


def test_a_newer_eternias_owner_of_another_data_folder_is_not_stopped(machine):
    machine.mine, machine.owner, machine.store = "old", "new", "/somewhere/else"
    with pytest.raises(OwnerRefused, match="Update this one"):
        current_owner(machine.root)
    assert machine.asked == []


def test_a_gateway_a_person_started_is_never_stopped(machine):
    """Killing mutation: drop the on_demand check, and a messaging gateway run by hand ends for good."""
    machine.argv = ["gateway", "run"]
    assert current_owner(machine.root) == "i1"
    machine.switch = None
    with pytest.raises(OwnerRefused, match="hermes gateway stop"):
        current_owner(machine.root)
    assert machine.asked == []


def test_no_second_owner_is_stopped_within_a_minute(machine):
    current_owner(machine.root)
    machine.owner = "old"  # a terminal brought the old version back
    assert current_owner(machine.root) == "i1+" and machine.asked == ["i1"]
    machine.now += 61
    assert current_owner(machine.root) == "i1++"


@pytest.fixture
def repaired(machine, monkeypatch):
    """An owner of this very install that runs on an engine's old copy, and this process on the repaired one."""

    old, new = (machine.root / "engines" / name / "site-packages" for name in ("speech-1", "speech-2"))
    for folder in (old, new):
        folder.mkdir(parents=True)
    machine.owner, machine.cwd, machine.engines, machine.new = "new", "/new", str(old), str(new)
    monkeypatch.setenv("HERMES_ENGINE_PACKS", str(new))
    return machine


def test_an_owner_on_other_engine_folders_finishes_its_reply_and_is_replaced(repaired):
    repaired.waiting = ["chat"]
    assert current_owner(repaired.root) == "i1" and repaired.asked == ["i1"]
    repaired.waiting = []
    assert current_owner(repaired.root) == "i1+" == current_owner(repaired.root)
    assert repaired.asked == ["i1", "i1"]


def test_a_repair_within_a_minute_of_the_last_change_is_not_waited_for(repaired):
    repaired.owner = "old"
    assert current_owner(repaired.root) == "i1+"
    repaired.engines = str(repaired.root / "engines" / "speech-1" / "site-packages")
    assert current_owner(repaired.root) == "i1++"


@pytest.mark.parametrize("case", ["other_install", "unreadable", "gone_and_reordered"])
def test_two_installs_keep_their_own_engines_and_what_cannot_be_told_changes_nothing(repaired, case, monkeypatch):
    if case == "other_install":
        repaired.cwd = "/other"
    elif case == "unreadable":
        repaired.engines = None
    else:
        two, link = repaired.root / "vertex", repaired.root / "link"
        two.mkdir()
        if os.name == "nt":  # a link needs a right there; letter case is the other spelling
            link = repaired.new.upper()
        else:
            link.symlink_to(repaired.new)
        monkeypatch.setenv("HERMES_ENGINE_PACKS", os.pathsep.join([repaired.new, str(two)]))
        repaired.engines = os.pathsep.join([str(two), str(repaired.root / "gone"), str(link)])
    assert current_owner(repaired.root) == "i1" and repaired.asked == []


USES, LEFT_OUT = {"speech": "/new"}, {"vertex": "damaged"}


@pytest.mark.parametrize("case, row", [
    ("none runs", None),
    ("ours", dict(this_install=True, answered=True, restarts_when_idle=True, engines=USES, problems=LEFT_OUT, ran=USES)),
    ("the other install's", dict(this_install=False, answered=True, restarts_when_idle=False, engines=USES, problems=LEFT_OUT, ran=USES)),
    ("a person's gateway", dict(this_install=True, answered=True, restarts_when_idle=False, engines=USES, problems=LEFT_OUT, ran=USES)),
    ("does not say", dict(this_install=True, answered=False, restarts_when_idle=True, engines=None, problems=None, ran=None)),
    ("silent", dict(this_install=None, answered=False, restarts_when_idle=False, engines=None, problems=None, ran=None))])
def test_each_process_says_which_engine_folders_it_uses(repaired, monkeypatch, case, row):
    from agent_runtime.serve.lifecycle import engine_report

    repaired.alive = case not in ("none runs", "silent")
    repaired.says = None if case == "does not say" else USES  # an older one, or one without Eternia's plugin
    repaired.cwd = "/other" if case == "the other install's" else repaired.cwd
    repaired.argv = ["gateway", "run"] if case == "a person's gateway" else repaired.argv
    monkeypatch.setattr("hermes_cli.gateway_runtime.discover_gateway_endpoint", lambda home: SimpleNamespace(
        state="absent" if case == "none runs" else "inaccessible"))
    monkeypatch.setattr(engine_report, "engines_here", lambda: ({}, {}, {}))
    serve = dict(process="serve", this_install=True, answered=True, restarts_when_idle=False, engines={}, problems={}, ran={})
    assert engine_report.engines_in_use(repaired.root) == {
        "contract": 1, "processes": [serve] if row is None else [serve, {"process": "chats", **row}]}


def test_two_engines_turned_on_at_once_are_one_look_at_a_running_owner(repaired, monkeypatch):
    from agent_runtime.serve.lifecycle import gateway_attach

    looks, looked = [], threading.Event()
    monkeypatch.setattr(gateway_attach, "RENEW_AFTER_SECONDS", 0.1)
    monkeypatch.setattr(gateway_attach, "start_session_owner", lambda home: looks.append(home) or looked.set())
    for _engine in range(2):
        gateway_attach.renew_session_owner_soon(repaired.root)
    assert looked.wait(5)
    time.sleep(0.15)
    assert looks == [repaired.root]


@pytest.fixture
def owners(tmp_path, monkeypatch):
    """This account's owner and another's, each answering what it runs."""

    from agent_runtime import store
    from agent_runtime.store.session_owner import OwnerChat, OwnerWork

    mine, other = tmp_path / "mine", tmp_path / "other"
    chat = OwnerChat("neko", mine, "c")
    box = SimpleNamespace(mine=mine, alive={1, 2}, ended=[], argv={1: ["--idle-exit"], 2: ["--idle-exit"]},
                           work={mine: OwnerWork(), other: OwnerWork((chat, chat))})
    monkeypatch.setattr(owner_change, "_other_roots", lambda root: [other])
    monkeypatch.setattr(owner_change, "_owner_pid", lambda home, any_install: {mine: 1, other: 2}[home])
    monkeypatch.setattr(store, "owner_work", lambda home: box.work[home])
    monkeypatch.setattr(owner_change, "_process", lambda pid: (box.argv[pid], None, None))
    monkeypatch.setattr(owner_change, "_ask_to_leave",
                        lambda home: box.work[home].busy or box.alive.discard({mine: 1, other: 2}[home]))
    monkeypatch.setattr(owner_change, "pid_alive", lambda pid: pid in box.alive)
    monkeypatch.setattr(owner_change, "_end_owner_now", lambda home, pid: box.ended.append(pid) or not box.alive.discard(pid))
    monkeypatch.setattr(owner_change, "REPLY_ENDS_WITHIN_S", 0.2)
    return box


def test_a_stop_without_force_leaves_another_accounts_reply_alone_and_counts_it(owners):
    """Killing mutation: ignore the other roots when not forced, and their reply is ended without a word."""
    assert tuple(stop_session_owner(owners.mine, every_account=True)) == ("replying", 0, 2, None)
    assert owners.alive == {1, 2}
    assert tuple(stop_session_owner(owners.mine)) == ("gone", 0, 0, None)
    assert owners.alive == {2} and owners.ended == []


def test_a_forced_stop_ends_what_did_not_finish_in_time(owners):
    assert tuple(stop_session_owner(owners.mine, force=True, every_account=True)) == ("gone", 0, 2, None)
    assert owners.alive == set() and owners.ended == [2]


def test_a_silent_owner_is_said_to_be_there_still(owners):
    owners.work[owners.mine] = owners.work[owners.mine]._replace(answered=False)
    assert stop_session_owner(owners.mine)[0::3] == ("still_here", "owner_silent")


def test_a_gateway_a_person_started_is_counted_and_left_running(owners):
    owners.argv[2] = ["gateway", "run"]
    assert stop_session_owner(owners.mine, every_account=True).state == "replying"
    assert tuple(stop_session_owner(owners.mine, force=True, every_account=True)) == ("still_here", 0, 2, "owner_not_ours")
    assert owners.alive == {2} and owners.ended == []
