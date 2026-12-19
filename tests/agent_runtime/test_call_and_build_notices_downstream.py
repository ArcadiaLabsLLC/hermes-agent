"""A paired computer's call and the installed build tell the list push when to re-read, and only the operator
hears a call."""

from __future__ import annotations

import subprocess
import threading
from types import SimpleNamespace

from agent_runtime.install_roots import build_watch
from agent_runtime.peer_calls.pair_call import changes
from agent_runtime.peer_calls.pair_call.dialer import CallDialer
from agent_runtime.peer_calls.pair_call.registry import CallRegistry
from agent_runtime.serve.rpc.serve_rpc import RpcContext
from agent_runtime.serve.rpc.serve_rpc.account_fence import list_notice_readable
from agent_runtime.serve.socket import list_changes
from agent_runtime.vocabulary.callers import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests.waiting import wait_until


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
    heard: list[int] = []
    monkeypatch.setattr(changes, "_listeners", [lambda: heard.append(1)])
    registry, call = CallRegistry(), _Call()
    registry.add(call)
    assert len(heard) == 1
    dialer = CallDialer(None, "far1", lambda: None)
    dialer.last_failure = "unreachable"
    assert len(heard) == 2
    dialer.last_failure = "unreachable"
    assert len(heard) == 2
    dialer.last_failure = "Traceback boom"
    assert dialer.last_failure == "dial_failed" and len(heard) == 3
    call.is_open = False
    call.listener(call)
    assert len(heard) == 4


def _device() -> RpcContext:
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="read"))


def test_a_paired_device_never_hears_a_call_notice():
    """Kills: _hears_calls returning True (a paired device hears this computer's calls)."""
    assert list_notice_readable({"kind": "calls"}, {}, _device()) is False
    console = RpcContext(caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="c", transport="socket"))
    assert list_notice_readable({"kind": "calls"}, {}, console) is True


def _git(repo, *args) -> None:
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True,
                   capture_output=True)


def test_a_moved_head_tells_each_listener_once(tmp_path, monkeypatch):
    """Kills: skipping on_change() in build_watch._watch_loop (a moved HEAD is silent)."""
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "one")
    monkeypatch.setattr(build_watch, "_watcher", None)
    reads: list[int] = []
    real = build_watch.build_signature
    monkeypatch.setattr(build_watch, "build_signature", lambda paths: reads.append(1) or real(paths))
    heard: list[int] = []
    wanted = [True]
    assert build_watch.watch_build(lambda: heard.append(1), lambda: wanted[0], root=tmp_path, interval=0.05)
    wait_until(lambda: len(reads) >= 2, what="the watcher's first look")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "two")
    wait_until(lambda: len(heard) == 1, what="the build notice")
    wanted[0] = False
    wait_until(lambda: build_watch._watcher is None, what="the watcher to end")
    assert heard == [1]


def test_the_list_push_starts_the_build_watch(monkeypatch):
    """Kills: dropping the watch_build call in follow_chat_moves (no build notice is ever published)."""
    from agent_runtime import install_roots

    started = []
    published = []
    monkeypatch.setattr(install_roots, "watch_build", lambda on_change, wanted: started.append(on_change),
                        raising=False)
    monkeypatch.setattr(list_changes, "_follower", threading.Thread())
    monkeypatch.setattr(list_changes, "publish_list_change", lambda kind, facts, **kw: published.append((kind, facts)))
    list_changes.follow_chat_moves()
    assert len(started) == 1
    started[0]()
    assert published == [(list_changes.ListKind.BUILD, {})]
