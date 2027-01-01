"""A paired computer's call and the installed build tell the list push when to re-read, and only the operator
hears a call."""

from __future__ import annotations

import subprocess
import threading
from types import SimpleNamespace

from agent_runtime.build_identity import BuildWatch
from agent_runtime.peer_calls.pair_call.dialer import CallDialer
from agent_runtime.peer_calls.pair_call.registry import CallRegistry
from agent_runtime.serve_methods.serve_rpc import RpcContext
from agent_runtime.rpc_methods.account_fence import access_check, list_notice_access
from agent_runtime.serve.socket import list_changes
from agent_runtime.workspace_access import Access
from agent_runtime.vocabulary.callers import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller


class _Call:
    call_id = "c1"
    dialer_install = "me"

    def __init__(self) -> None:
        self.far = SimpleNamespace(install_id="far1")
        self.is_open = True
        self.listener = None

    def on_close(self, listener) -> None:
        self.listener = listener

    def close(self, reason: str = "") -> None:
        self.is_open = False

    def describe(self) -> dict:
        return {}


def test_a_subscriber_hears_open_redial_and_drop_once_each(monkeypatch):
    """Kills: skipping calls_changed() in CallRegistry.add (no open notice); the last_failure setter notifying
    only on a state change (a redial's new failure is silent)."""
    heard: list = []
    monkeypatch.setattr(list_changes, "publish_list_change", lambda kind, facts, **_: heard.append(kind))
    registry, call = CallRegistry(), _Call()
    registry.add(call)
    assert len(heard) == 1
    dialer = CallDialer(registry, "far1", lambda: None)
    dialer.last_failure = "unreachable"
    assert len(heard) == 2
    dialer.last_failure = "unreachable"
    assert len(heard) == 2
    dialer.last_failure = "Traceback boom"
    assert dialer.last_failure == "dial_failed" and len(heard) == 3
    call.is_open = False
    call.listener(call)
    assert len(heard) == 4


def test_a_dialer_sleeps_on_its_call_and_a_stop_wakes_it():
    registry, looks = CallRegistry(), []

    class Counted(_Call):
        @property
        def is_open(self):
            looks.append(1)
            return self.opened

        @is_open.setter
        def is_open(self, opened):
            self.opened = opened

        def on_close(self, listener):
            self.listeners = [*getattr(self, "listeners", ()), listener]

    def dialer():
        made = CallDialer(registry, "far1", lambda: "unreachable", backoff_first=0.01)
        made.start()
        for _ in range(200):
            if made.state == "connected" and looks:
                break
            threading.Event().wait(0.01)
        return made

    registry.add(call := Counted())
    looks.clear()
    first = dialer()
    threading.Event().wait(0.7)
    assert len(looks) <= 2, "it looks at a call that stands"
    first.stop()
    first.join(2)
    assert first.state == "stopped"

    second = dialer()
    call.is_open = False
    for listener in call.listeners:
        listener(call)
    for _ in range(200):
        if second.last_failure == "unreachable":
            break
        threading.Event().wait(0.01)
    assert second.last_failure == "unreachable", "it dials again once the call closed"
    second.stop()
    second.join(2)


def _device() -> RpcContext:
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="read"))


def test_a_paired_device_never_hears_a_call_notice():
    """Kills: _hears_calls returning True (a paired device hears this computer's calls)."""
    calls = {"kind": "calls"}
    assert list_notice_access(access_check({}, _device()), calls) is Access.DENIED
    console = RpcContext(caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="c", transport="socket"))
    assert list_notice_access(access_check({}, console), calls) is Access.ALLOWED


def _git(repo, *args) -> None:
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True,
                   capture_output=True)


def test_each_build_watch_sees_a_moved_head_once(tmp_path):
    """Kills: BuildWatch.moved keeping its old signature (one move is told on every later look)."""
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "one")
    first, second = BuildWatch(tmp_path), BuildWatch(tmp_path)
    assert not first.moved() and not second.moved()
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "two")
    assert [first.moved(), first.moved()] == [True, False]
    assert [second.moved(), second.moved()] == [True, False]


def test_the_list_push_tells_a_moved_build_once(monkeypatch):
    """Kills: dropping the build publish in list_changes._follow (no build notice is ever published)."""
    from agent_runtime.store import event_rotation

    class _Moved:
        looks = [True, False]

        def moved(self) -> bool:
            return self.looks.pop(0)

    published = []
    monkeypatch.setattr(BuildWatch, "of_running_build", classmethod(lambda cls: _Moved()))
    monkeypatch.setattr(list_changes, "publish_list_change", lambda kind, facts, **kw: published.append((kind, facts)))
    monkeypatch.setattr(list_changes.LIST_SUBSCRIPTIONS, "has_subscribers", lambda: False)
    monkeypatch.setattr(list_changes, "_follower", threading.Thread())
    list_changes._follow(event_rotation.log_end_offset())
    assert published.count((list_changes.ListKind.BUILD, {})) == 1
