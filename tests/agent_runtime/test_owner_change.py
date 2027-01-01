"""Which other Hermes keeps a root's chats, how the person stops it, and what is ended before an install's files are
replaced. The others here are what the control socket and the process table say of them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.serve.lifecycle import owner_change
from agent_runtime.serve.lifecycle.owner_change import other_hermes, stop_other_hermes, stop_session_owner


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


def test_a_stop_counts_what_another_serve_runs(owners, monkeypatch):
    """Another account's Eternia runs its chats itself: a reply there is waited for, its program is not ours to end."""
    monkeypatch.setattr(owner_change, "_owner_pid", lambda home, any_install: None)
    monkeypatch.setattr(owner_change, "hermes_inside_eternia", lambda home: 2 if home != owners.mine else None)
    assert tuple(stop_session_owner(owners.mine, every_account=True)) == ("replying", 0, 2, None)
    assert tuple(stop_session_owner(owners.mine, force=True, every_account=True)) == ("gone", 0, 2, None)
    assert owners.alive == {1, 2} and owners.ended == []


@pytest.fixture
def there(tmp_path, monkeypatch):
    """One Hermes that keeps the chats of a root."""
    from agent_runtime import store
    from agent_runtime.store.session_owner import OwnerChat, OwnerWork

    chat = OwnerChat("neko", tmp_path, "c")
    box = SimpleNamespace(root=tmp_path, pid=7, born=50.0, argv=["gateway", "run"], env={}, by="manual", work=OwnerWork((chat,)),
                          ended=[], service=[])

    def ends(_root, pid):
        box.ended.append(pid)
        box.pid = None
        return True

    monkeypatch.setattr(owner_change, "_owner_pid", lambda home, any_install: box.pid)
    monkeypatch.setattr(owner_change, "_process", lambda pid: (box.argv, box.env, None))
    monkeypatch.setattr("agent_runtime.vocabulary.parent_watch.process_create_time", lambda pid: box.born)
    monkeypatch.setattr("gateway.control_socket.query_gateway_control", lambda *a, **k: {"launch_supervisor": box.by})
    monkeypatch.setattr(store, "owner_work", lambda home: box.work)
    monkeypatch.setattr(owner_change, "_end_owner_now", ends)
    monkeypatch.setattr(owner_change, "_stop_its_service", lambda root: box.service.append(root) or ends(root, "service"))
    monkeypatch.setattr(owner_change, "_gone", lambda pid, within: box.pid is None)
    monkeypatch.setattr(owner_change, "_unit_of", lambda pid: None, raising=False)
    return box


@pytest.mark.parametrize("argv, env, by, kind", [
    (["gateway", "run"], {}, "systemd", "service"), (["gateway", "run"], {}, "manual", "terminal"),
    (["gateway", "run", "--idle-exit"], {}, "manual", "terminal"),
    (["gateway", "run", "--idle-exit"], {"HERMES_LAUNCHER_SPAWNED": "1"}, "manual", None)])
def test_an_attach_says_who_else_runs_the_chats(there, argv, env, by, kind):
    there.argv, there.env, there.by = argv, env, by
    found = other_hermes(there.root)
    assert (found and tuple(found)) == (kind and (kind, 7, 50.0, 1))


_USER = "/user.slice/user-1000.slice/user@1000.service/app.slice/"


@pytest.mark.parametrize("unit, main, argv, env, tty, kind", [
    (_USER + "vte-spawn-1.scope", 0, [], {}, True, "terminal"),  # a desktop's terminal; a scope is never started again
    (_USER + "app-org.kde.konsole@1.service", 3, [], {}, True, "terminal"),  # a terminal that is itself a unit
    (_USER + "hermes-gateway.service", 7, [], {}, False, "service"),
    (_USER + "hermes-gateway.service", 6, [], {}, True, "service"),  # its main process starts it, on a console
    (_USER + "hermes-gateway.service", 3, [], {}, False, "service"),  # deeper below a wrapper, and no terminal
    (_USER + "hermes-gateway.service", None, [], {}, True, "service"),  # systemd does not say
    (_USER + "hermes-gateway.service/part", 0, [], {}, True, "service"), (None, 0, [], {}, True, "service"),
    (_USER + "vte-spawn-1.scope", 0, ["--external-supervisor"], {}, True, "service"),
    (_USER + "vte-spawn-1.scope", 0, [], {"HERMES_S6_SUPERVISED_CHILD": "1"}, True, "service")])
def test_a_desktops_terminal_is_no_service(there, monkeypatch, unit, main, argv, env, tty, kind):
    """systemd marks whatever runs below one of its units, so such a Hermes names systemd as who started it. MUTATION:
    call it a terminal where nothing can be read, and a service is ended by hand and started again at once."""
    there.by, there.argv, there.env = "systemd", ["gateway", "run", *argv], env
    monkeypatch.setattr(owner_change, "_unit_of", lambda pid: unit)
    monkeypatch.setattr(owner_change, "_main_process", lambda of: main)
    monkeypatch.setattr(owner_change, "_parent_and_terminal", lambda pid: (6, tty))
    assert other_hermes(there.root).kind == kind


def test_only_the_hermes_the_person_saw_is_stopped(there):
    saw = {"pid": 7, "started_at": 50.0}
    assert tuple(stop_other_hermes(there.root, **saw))[:2] == ("replying", 1)
    there.born = 60.0  # the number was used again
    assert stop_other_hermes(there.root, **saw, force=True).state == "changed" and there.ended == []
    assert stop_other_hermes(there.root, pid=7, started_at=60.0, force=True).state == "gone" and there.ended == [7]
    assert stop_other_hermes(there.root, **saw).state == "gone"


def test_a_service_is_stopped_by_who_runs_it(there):
    """MUTATION: end its process and its manager starts it again at once."""
    there.by = "systemd"
    assert stop_other_hermes(there.root, pid=7, started_at=50.0, force=True).state == "gone"
    assert there.service == [there.root]
