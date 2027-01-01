"""``runtime.loaded_code``: what Eternia's profiler reads of both programs, and that nobody else is answered."""

from __future__ import annotations

import asyncio
import os
import re

import pytest

from agent_runtime.serve.lifecycle import loaded_report
from agent_runtime.serve.lifecycle.loaded_report import LOADED_VERB, say_what_is_loaded
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import (
    CALLER_COMPUTER, CALLER_DEVICE, CALLER_PEER, CALLER_UNKNOWN, COMPUTER_GRANT_ACCOUNT, DEVICE_KIND_CHANNEL, LOCAL_CONSOLE, STDIO_OWNER,
    TIER_CONSOLE, UNKNOWN_CALLER, RpcCaller)

METHOD = "runtime.loaded_code"


def _ask(caller, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "l", "method": METHOD, "params": params},
                                    serve_rpc.RpcContext(caller=caller))


@pytest.mark.parametrize("caller", [
    RpcCaller(kind=CALLER_DEVICE, device_id="d", device_tier=TIER_CONSOLE, namespace="another account"),
    RpcCaller(kind=CALLER_DEVICE, device_id="d", device_tier=TIER_CONSOLE),
    RpcCaller(kind=CALLER_DEVICE, device_id="bot", device_tier=TIER_CONSOLE, device_kind=DEVICE_KIND_CHANNEL),
    RpcCaller(kind=CALLER_COMPUTER, computer_id="c", computer_grant=COMPUTER_GRANT_ACCOUNT),
    RpcCaller(kind=CALLER_PEER, peer_install_id="inst_aaaaaaaaaaaa"),
    RpcCaller(kind=CALLER_UNKNOWN), UNKNOWN_CALLER,
], ids=["another account's device", "own device", "bot", "computer", "peer", "unplaced", "unknown"])
def test_the_serve_answers_nobody_but_this_computers_owner(caller, monkeypatch):
    # MUTATION: take the method out of LOCAL_CONSOLE_METHODS and a paired device is answered.
    monkeypatch.setattr(loaded_report, "loaded_code", lambda home: pytest.fail("it was read for a stranger"))
    assert "result" not in _ask(caller) and _ask(caller)["error"]["data"]["reason"]


def test_no_chat_connection_and_no_tool_of_an_agent_has_the_call():
    from agent_runtime.chat_binding.acting_account import _SENDS
    from agent_runtime.serve_process.gateway_verbs import DEVICE_VERBS
    from tools.registry import discover_builtin_tools, registry

    discover_builtin_tools()
    names = [*_SENDS, *DEVICE_VERBS, *registry.get_all_tool_names()]
    assert len(names) > 60 and not [name for name in names if "loaded" in name]


@pytest.mark.skipif(os.name == "nt", reason="the pipe's own rights hold there")
def test_both_programs_say_names_and_sizes_to_this_computers_user_alone(tmp_path, monkeypatch):
    from gateway import control_socket

    monkeypatch.setattr(control_socket.GatewayControlServer, "__init__", control_socket.GatewayControlServer.__init__)
    monkeypatch.setattr("hermes_constants.get_default_hermes_root", lambda home=None: tmp_path)
    for _profile in range(2):
        say_what_is_loaded()

    async def asked():
        server = control_socket.GatewayControlServer(tmp_path, verb_handlers={"active-work": dict})
        assert await server.start()
        try:
            assert server._bind_path.stat().st_mode & 0o077 == 0  # the system lets no other user connect
            assert {"identify", "active-work", LOADED_VERB} <= set(server._handlers)
            return await asyncio.to_thread(_ask, LOCAL_CONSOLE)
        finally:
            await server.stop()

    said = asyncio.run(asked())["result"]
    alone = _ask(STDIO_OWNER)["result"]
    assert [row["process"] for row in said["processes"]] == ["serve", "chats"]
    assert [row["process"] for row in alone["processes"]] == ["serve"]
    for row in said["processes"]:
        assert set(row) == {"process", "modules", "bytes", "owners", "packages"} and row["modules"] > 100
        for package in row["packages"]:
            assert set(package) == {"name", "owner", "modules", "bytes"} and re.fullmatch(r"[\w.-]+", package["name"])
