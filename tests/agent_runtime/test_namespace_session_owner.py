"""``hermes namespace delete | move | reset`` and the namespace's session owner, which goes on after Eternia closes: one that
works keeps every byte there, an idle one is ended first, and none starts while the verb runs. Scratch folders only."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import namespace_layout as ns, stamped_manifest, write_manifest
from agent_runtime.namespace_admin import namespace_admin as admin
from agent_runtime.serve.lifecycle import owner_change
from agent_runtime.store import session_owner
from agent_runtime.store.session_owner import OwnerChat, OwnerWork
from gateway.runtime_ownership import OwnershipConflict, ProfileOwnership
from hermes_cli.namespace_cmd import serve_evidence

SERVE = serve_evidence()
QA = "stagec-smoke"
WAITED = 0.2


@pytest.fixture
def place(tmp_path, monkeypatch):
    """A namespace with a chat in the root's profile and one in ``neko``'s."""
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)
    env = {"HERMES_DEPENDENCY_ROOT": str(tmp_path / ".hermes")}
    item = ns.layout(QA, env)
    for name in ("state.db", "profiles/neko/state.db", "agent-runtime/agents/neko.json"):
        (item.root / name).parent.mkdir(parents=True, exist_ok=True)
        (item.root / name).write_text(name, encoding="utf-8")
    write_manifest(item.manifest_path, stamped_manifest({"schema": 1, "id": QA}))
    moved = tmp_path / "elsewhere"
    verbs = {"delete": lambda serve=SERVE: admin.delete(QA, env, serve=serve),
             "reset": lambda serve=SERVE: admin.reset(QA, env, serve=serve),
             "move": lambda serve=SERVE: admin.move(QA, str(moved), env, serve=serve)}
    return SimpleNamespace(env=env, root=item.root, neko=item.root / "profiles" / "neko", moved=moved / QA, verbs=verbs,
                           busy=lambda: admin.list_namespaces(env, serve=SERVE)["namespaces"][0]["busy"])


@pytest.fixture
def owner(place, monkeypatch):
    """An owner of one of the namespace's homes: it holds the real lock, and this says what it answers."""
    held = ProfileOwnership()
    box = SimpleNamespace(home=place.root, pid=4242, argv=["gateway", "run", "--idle-exit"], work=OwnerWork(), asked=[],
                          leaves=True, start=lambda home: (setattr(box, "home", home), held.reserve([home])))

    def ask(home):
        box.asked.append(home)
        if box.leaves:
            held.close()
        return True

    for name in ("gateway.status.live_gateway_pid_for_home", "gateway.runtime_ownership.live_runtime_owner"):
        monkeypatch.setattr(name, lambda home: box.pid if home == box.home and held.homes else None)
    monkeypatch.setattr("agent_runtime.store.owner_work", lambda home: box.work)
    monkeypatch.setattr(owner_change, "_process", lambda pid: (box.argv, None, None))
    monkeypatch.setattr(owner_change, "_ask_to_leave", ask)
    monkeypatch.setattr(owner_change, "pid_alive", lambda pid: bool(held.homes))
    monkeypatch.setattr(owner_change, "_LEAVES_WITHIN_S", WAITED)
    yield box
    held.close()


def _bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def _refused_and_whole(place, verb):
    before = _bytes(place.root)
    with pytest.raises(ns.NamespaceRefused) as refused:
        place.verbs[verb]()
    after = _bytes(place.root)
    assert refused.value.reason.value == "namespace_busy" and not place.moved.exists()
    assert {name: after.get(name) for name in before} == before
    return refused.value.detail


@pytest.mark.parametrize("kind", ["working", "with a helper running", "of a profile", "silent", "starting", "started by a person"])
def test_an_owner_that_can_not_be_ended_keeps_every_byte(place, owner, kind):
    chat = OwnerChat("neko", place.neko, "c")
    owner.start(place.neko if kind == "of a profile" else place.root)
    owner.work = {"with a helper running": OwnerWork(background=(("d1", chat),)), "silent": OwnerWork(answered=False),
                  "starting": OwnerWork(), "started by a person": OwnerWork()}.get(kind, OwnerWork((chat,)))
    if kind == "starting":  # it has the lock and has not said yet who it is
        owner.pid = None
    if kind == "started by a person":
        owner.argv = ["gateway", "run"]
    why = {"silent": "session_owner_silent", "starting": "session_owner_silent",
           "started by a person": "session_owner_not_ours"}.get(kind, "session_owner_working")
    assert place.busy() == why
    for verb in place.verbs:
        assert why in _refused_and_whole(place, verb)
    assert owner.asked == []


@pytest.mark.parametrize("verb", ["delete", "reset", "move"])
def test_an_idle_owner_is_ended_first_and_none_starts_while_the_verb_runs(place, owner, verb, monkeypatch):
    from hermes_cli.gateway_runtime import _update_fenced

    owner.start(place.root)
    assert place.busy() is None
    empty, tried = admin._empty, []

    def emptied(folder, keep):
        if folder == place.root:
            for home in (place.root, place.neko):
                with pytest.raises(OwnershipConflict):
                    ProfileOwnership().reserve([home])
            tried.append(_update_fenced({place.root}))
        empty(folder, keep)
        if folder == place.root:  # what holds the namespace is there to the end
            tried.append(_update_fenced({place.root}) and (place.neko / "gateway.lock").exists())

    monkeypatch.setattr(admin, "_empty", emptied)
    chats = {name: text for name, text in _bytes(place.root).items() if name.endswith((".db", "neko.json"))}
    assert place.verbs[verb]()["ok"] is True
    assert owner.asked == [place.root] and tried == [True, True]
    assert set(_bytes(place.root)) == ({"namespace.json"} if verb == "reset" else set())
    assert place.root.exists() is (verb == "reset") and not place.neko.exists()
    if verb == "move":
        assert _bytes(place.moved).items() >= chats.items() and set(_bytes(place.moved)) == {*chats, "namespace.json"}


def test_an_owner_that_does_not_leave_in_time_refuses(place, owner):
    owner.start(place.root)
    owner.leaves = False
    assert "session_owner_did_not_leave" in _refused_and_whole(place, "delete")
    assert owner.asked == [place.root] and not (place.root / ".hermes-update-in-progress").exists()


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX") or sys.platform == "win32", reason="no socket file")
def test_a_socket_a_killed_owner_left_does_not_keep_a_move_back(place, monkeypatch):
    monkeypatch.chdir(place.root)  # a socket's path may only be short
    with socket.socket(socket.AF_UNIX) as left:
        left.bind("gateway.sock")
    assert place.verbs["move"]()["ok"] is True
    assert not place.root.exists() and set(_bytes(place.moved)) == {
        "state.db", "profiles/neko/state.db", "agent-runtime/agents/neko.json", "namespace.json"}
    assert not (place.moved / "gateway.sock").exists()


@pytest.mark.parametrize("verb", ["delete", "reset", "move"])
def test_what_linked_profiles_lead_to_stays_whole(place, owner, verb, tmp_path):
    outside = tmp_path / "outside"
    (place.root / "profiles").rename(outside)
    try:
        (place.root / "profiles").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this account may make no links")
    owner.start(outside / "neko")  # idle, and not this namespace's
    before = _bytes(outside)
    assert place.verbs[verb]()["ok"] is True
    assert _bytes(outside) == before and owner.asked == []


@pytest.mark.timeout(60)
def test_a_real_owner_that_hangs_keeps_the_namespace_and_an_idle_one_leaves_it(place, tmp_path, monkeypatch):
    """A gateway in a process of its own, serving the profile too: stopped it answers nothing and nothing is removed; idle it ends itself; and one
    started while the namespace is emptied gives up. Only the processes started here are ended."""
    from gateway.control_socket import query_gateway_control
    from tests._downstream.load_wait import wait_for

    (tmp_path / "home").mkdir()
    for home in (place.root, place.neko):  # no store of ours: it makes its own
        (home / "state.db").unlink()
        (home / "config.yaml").write_text("gateway:\n  multiplex_profiles: true\n", encoding="utf-8")
    surroundings = {**os.environ, "HOME": str(tmp_path / "home"), "HERMES_HOME": str(place.root),
                    "XDG_STATE_HOME": str(tmp_path / "state"), "HERMES_AGENT_RUNTIME_ROOT": str(place.root / "agent-runtime"),
                    "HERMES_DISABLE_LAZY_INSTALLS": "1"}  # no installer of its own that outlives it
    started = []

    def start():
        with (tmp_path / "owner.log").open("ab") as log:
            started.append(subprocess.Popen([sys.executable, "-m", "gateway.run"], env=surroundings, stdout=log, stderr=log))
        return started[-1]

    @contextmanager
    def one_starts_in_between(root):
        with SERVE.owners_away(root) as held:
            # The idle one is gone before anything is removed: ended, and at most its last thread not yet off the table.
            assert owner.wait(2) is not None
            assert start().wait(20) != 0
            yield held

    process = owner_change._process  # the one thing told: a client started it, so it is ours to end
    monkeypatch.setattr(owner_change, "_process", lambda pid: (["--idle-exit", *process(pid)[0]], *process(pid)[1:]))
    try:
        owner = start()
        wait_for(lambda: owner.poll() is not None or query_gateway_control(place.root, "active-work", timeout=2.0), 30)
        assert owner.poll() is None, (tmp_path / "owner.log").read_text(encoding="utf-8")[-3000:]
        assert place.busy() is None and (place.neko / "gateway.lock").stat().st_size
        if hasattr(signal, "SIGSTOP"):  # Windows has no such stop; there the rest is what matters
            monkeypatch.setattr(session_owner, "_ANSWER_WITHIN_S", 0.3)
            owner.send_signal(signal.SIGSTOP)
            try:
                assert "session_owner_silent" in _refused_and_whole(place, "delete")
            finally:
                owner.send_signal(signal.SIGCONT)
            monkeypatch.setattr(session_owner, "_ANSWER_WITHIN_S", 2.0)
        assert place.verbs["delete"](SERVE._replace(owners_away=one_starts_in_between))["ok"] is True
        assert not place.root.exists() and len(started) == 2
    finally:
        for child in started:
            if child.poll() is None:
                child.kill()
                child.wait()
