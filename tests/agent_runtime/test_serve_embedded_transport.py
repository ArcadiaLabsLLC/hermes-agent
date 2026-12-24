"""The serve's third transport (in-memory pipe) and the shell seam it runs under — plan Stage 2
steps 1, 2 and 10.

* Golden parity: the same ``runtime.*`` requests through the desktop serve (stdio, daemon shell)
  and the embedded serve (in-memory pipe, embedded shell) produce identical frames.
* The shell split: the embedded serve spawns no process and writes no pid registry row; the
  desktop serve, run the same way, does both (the positive control).
* An embedded shell refuses the daemon-only levers.
* Only the host app's own pipe hears pushes, and its agents' shared skills are installed.
"""

from __future__ import annotations

import json
import subprocess
import threading

import pytest

from agent_runtime.secret_files import unbind_host_store
from agent_runtime.serve_process.in_memory import EmbeddedServe, InMemoryPipe
from agent_runtime.serve_process.session import ServeSession
from agent_runtime.serve_process.shell import EMBEDDED_NOT_APPLICABLE, EmbeddedShell
from hermes_cli.harness_parts.chat_turn_argv import serve_harness
from tests.agent_runtime.host_store_fake import FakeHostSecureStore
from tests.agent_runtime.serve_transport_parity import (
    WAIT_SECONDS,
    _use_app_folder,
    assert_transport_parity,
    frame_differences,
    normalize,
    rpc,
    run_in_memory,
    run_stdio,
)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace

REQUESTS = [
    rpc("unknown", "runtime.nope"),
    rpc("bad-params", "runtime.office.get"),
    {"jsonrpc": "1.0", "id": "bad-version", "method": "runtime.office.get"},
    rpc("maps", "runtime.map.list"),
    rpc("admission", "runtime.admission.status"),
]


def test_the_same_runtime_requests_produce_identical_frames_over_both_transports(tmp_path, monkeypatch):
    result = assert_transport_parity(tmp_path, monkeypatch, REQUESTS)

    replies = result["normalized"]["by_id"]
    # The comparison had something to compare: every request was answered on both legs.
    assert {"unknown", "bad-params", "bad-version", "maps", "admission"} <= set(replies)
    assert replies["unknown"][0]["error"]["code"] == -32601
    # Positive control: the comparison is not vacuous — one changed reply is a difference.
    embedded = normalize(result["embedded"], tmp_path / "embedded-app")
    embedded["by_id"]["maps"] = [{**embedded["by_id"]["maps"][0], "result": {"maps": ["x"], "count": 1}}]
    assert frame_differences(result["normalized"], embedded)


def test_the_embedded_shell_spawns_nothing_and_advertises_nothing(tmp_path, monkeypatch):
    from agent_runtime.build_identity.process_stamp import reset_build_stamp_cache

    spawned: list = []
    real_popen = subprocess.Popen

    def recording_popen(*args, **kwargs):
        spawned.append(args[0] if args else kwargs.get("args"))
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    reset_build_stamp_cache()
    embedded = run_in_memory(REQUESTS, tmp_path / "embedded-app", monkeypatch)
    embedded_spawns = list(spawned)
    embedded_root = tmp_path / "embedded-app" / "hermes" / "agent-runtime"

    reset_build_stamp_cache()
    desktop = run_stdio(REQUESTS, tmp_path / "desktop-app", monkeypatch)
    desktop_root = tmp_path / "desktop-app" / "hermes" / "agent-runtime"
    reset_build_stamp_cache()

    ready = next(f for f in embedded if f.get("event") == "ready")
    assert embedded_spawns == []
    assert ready["instance"]["outcome"] == EMBEDDED_NOT_APPLICABLE
    # The root token guards the phone's call door (the one socket an embedded serve opens).
    assert ready["auth"]["token_file"] == "minted"
    assert ready["build"]["source"] != "git"
    assert not (embedded_root / "serve_instances").exists()
    # Positive control: the desktop serve, same requests, same process, spawns git for its build
    # stamp and writes (then removes) its registry row.
    assert spawned[len(embedded_spawns):], "the desktop leg spawned nothing — the control is broken"
    assert (desktop_root / "serve_instances").is_dir()
    assert next(f for f in desktop if f.get("event") == "ready")["build"]["source"] == "git"


@pytest.mark.parametrize("lever", [{"socket_lane": True}, {"service": True},
                                   {"record_end_reason": True}, {"parent_pid": 1}])
def test_an_embedded_shell_refuses_the_daemon_levers(lever):
    with pytest.raises(ValueError, match="no process to own"):
        ServeSession(InMemoryPipe(), None, shell=EmbeddedShell(), **lever)
    # Positive control: the same shell with no lever constructs.
    ServeSession(InMemoryPipe(), None, shell=EmbeddedShell())


SUBSCRIBES = [
    rpc("lists", "runtime.lists.subscribe"),
    rpc("agents", "runtime.persona.instance.subscribe", {"workspace_id": WORKSPACE}),
    rpc("peers", "runtime.gateway.peers.subscribe"),
]


def test_only_the_host_apps_own_pipe_is_pushed_to(tmp_path, monkeypatch):
    """The phone's app hears a list move over its own pipe; a desktop's stdio client stays refused.

    Killing mutation: ``connection_key=None`` for the embedded pipe -> the first half; a key for every shell -> the last;
    no release when the serve ends -> the middle."""
    from agent_runtime.serve import PERSONA_INSTANCE_SUBSCRIPTIONS
    from agent_runtime.serve.socket.list_changes import ListKind, publish_list_change
    from agent_runtime.serve.socket.serve_peer_directory_subscriptions import PEER_DIRECTORY_SUBSCRIPTIONS
    from agent_runtime.store import WorkspaceStore

    _use_app_folder(tmp_path / "embedded-app", monkeypatch)
    _seed_workspace()
    lines, came = [], threading.Condition()

    def on_frame(line: str) -> None:
        with came:
            lines.append(json.loads(line) if line else {})
            came.notify_all()

    def heard(match) -> dict:
        with came:
            assert came.wait_for(lambda: any(map(match, lines)), WAIT_SECONDS), lines[-5:]
            return next(filter(match, lines))

    FakeHostSecureStore().bind(profile="push", store_root=tmp_path / "embedded-app")
    serve = EmbeddedServe(on_frame, harness=serve_harness())
    try:
        serve.start()
        for request in SUBSCRIBES:
            serve.send(json.dumps(request))
        for request in SUBSCRIBES:
            assert heard(lambda f: f.get("id") == request["id"])["result"]["subscribed"] is True
        WorkspaceStore().rename(WORKSPACE, "Moved")
        assert heard(lambda f: f.get("method") == "runtime.lists.changed")["params"]["workspace_id"] == WORKSPACE
    finally:
        serve.close()
        serve.wait(WAIT_SECONDS)
        unbind_host_store()
    # The pipe closed: nobody is told of a move any more.
    assert publish_list_change(ListKind.CALLS, {}) == 0
    assert PERSONA_INSTANCE_SUBSCRIPTIONS.publish(WORKSPACE, {}) == 0
    assert not PEER_DIRECTORY_SUBSCRIPTIONS.has_subscribers()

    desktop = normalize(run_stdio(SUBSCRIBES, tmp_path / "desktop-app", monkeypatch), tmp_path)["by_id"]
    assert {rid: frames[0]["error"]["data"]["reason"] for rid, frames in desktop.items()} == dict.fromkeys(
        ("lists", "agents", "peers"), "no_push_channel")


def test_an_embedded_serve_installs_the_shared_skills(tmp_path, monkeypatch):
    """A shipped agent names a shared skill; the phone's start puts it there, as the desktop's does."""
    run_in_memory([], tmp_path / "app", monkeypatch)
    assert (tmp_path / "app" / "hermes" / "shared" / "skills" / "harness-runtime-model" / "SKILL.md").is_file()
