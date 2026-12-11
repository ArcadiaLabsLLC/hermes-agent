"""``runtime.profile.identity.get``: the serve profile beside the terminal's sticky one, by one call.

Driven through ``handle_request`` (the serve dispatcher's entry), against the
hermetic home's real sticky marker (``hermes profile use`` writes it).
"""

from __future__ import annotations

import pytest

from agent_runtime.serve.call_authorization import STDIO_OWNER
from agent_runtime.serve_rpc import handle_request
from agent_runtime.serve_rpc import profile_identity as family
from agent_runtime.serve_rpc.protocol import DEFERRED, RpcContext


def _sticky(monkeypatch, *, serve: str, terminal: str) -> None:
    from hermes_cli.profiles import _get_active_profile_path

    # A serve pinned to ``serve`` (live: HERMES_PROFILE=base); the terminal's ``hermes profile use``.
    monkeypatch.setenv("HERMES_PROFILE", serve)
    marker = _get_active_profile_path()
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(f"{terminal}\n", encoding="utf-8")


def _get(context: RpcContext | None = None) -> dict:
    request = {"jsonrpc": "2.0", "id": "p1", "method": "runtime.profile.identity.get", "params": {}}
    return handle_request(request, context or RpcContext(caller=STDIO_OWNER))


@pytest.mark.parametrize(
    ("serve", "terminal", "differs"),
    [("base", "alice", True), ("base", "base", False)],
    ids=["terminal_profile_differs", "terminal_profile_is_the_serve_profile"],
)
def test_get_answers_the_serve_and_terminal_profiles(monkeypatch, serve, terminal, differs):
    _sticky(monkeypatch, serve=serve, terminal=terminal)

    result = _get()["result"]

    assert result == {
        "contract": family.PROFILE_IDENTITY_CONTRACT,
        "ok": True,
        "name": serve,
        "cli_active_profile": terminal,
        "cli_active_profile_differs": differs,
    }


def test_a_terminal_profile_switch_shows_on_the_next_call(monkeypatch):
    _sticky(monkeypatch, serve="base", terminal="base")
    before = _get()["result"]
    _sticky(monkeypatch, serve="base", terminal="alice")
    after = _get()["result"]

    assert (before["cli_active_profile_differs"], after["cli_active_profile_differs"]) == (False, True)
    assert after["cli_active_profile"] == "alice"


def test_get_runs_on_the_read_lane_when_the_transport_has_one(monkeypatch):
    _sticky(monkeypatch, serve="base", terminal="alice")
    builds: list = []

    frame = _get(RpcContext(caller=STDIO_OWNER, spawn_reply=lambda build: builds.append(build) or True))

    assert frame is DEFERRED
    assert builds.pop()()["result"]["cli_active_profile_differs"] is True
