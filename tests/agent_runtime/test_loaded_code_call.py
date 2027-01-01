"""What of the engine is loaded. ``runtime.loaded_code``: what Eternia's profiler reads of this program, and that nobody else is answered."""

from __future__ import annotations

import re

import pytest

from agent_runtime.serve.lifecycle import loaded_report
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import (
    CALLER_COMPUTER, CALLER_DEVICE, CALLER_PEER, CALLER_UNKNOWN, COMPUTER_GRANT_ACCOUNT, DEVICE_KIND_CHANNEL, LOCAL_CONSOLE,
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
    monkeypatch.setattr(loaded_report, "loaded_code", lambda: pytest.fail("it was read for a stranger"))
    assert "result" not in _ask(caller) and _ask(caller)["error"]["data"]["reason"]


def test_no_chat_connection_and_no_tool_of_an_agent_has_the_call():
    from agent_runtime.chat_binding.acting_account import _SENDS
    from agent_runtime.serve_process.gateway_verbs import DEVICE_VERBS
    from tools.registry import discover_builtin_tools, registry

    discover_builtin_tools()
    names = [*_SENDS, *DEVICE_VERBS, *registry.get_all_tool_names()]
    assert len(names) > 60 and not [name for name in names if "loaded" in name]


def test_it_says_names_and_sizes_and_nothing_else():
    (row,) = _ask(LOCAL_CONSOLE)["result"]["processes"]
    assert set(row) == {"process", "modules", "bytes", "owners", "packages", "kept"} and row["modules"] > 100
    for package in row["packages"]:
        assert set(package) == {"name", "owner", "modules", "bytes"} and re.fullmatch(r"[\w.-]+", package["name"])


def test_nothing_eternia_sends_starts_a_second_engine():
    """Upstream runs a turn in a second Python for a chat made without the person's settings, for a card of its board and
    for ``gateway.managed_workers``. Eternia and a device may ask for none of them; it switches the board's dispatcher off."""
    from agent_runtime.chat_binding.acting_account import _SENDS
    from agent_runtime.chat_tools.personas import REGISTRY_HYGIENE_BLOCKED_TOOLSETS
    from agent_runtime.serve_process.gateway_verbs import DEVICE_VERBS
    from gateway.session_policy import BYPASS_FIELDS

    asked = [*_SENDS.values(), *(verb.params for verb in DEVICE_VERBS.values())]
    # MUTATION: let ``session.create`` take ``safe_mode`` and this names it.
    assert not {"kanban", *BYPASS_FIELDS} & set().union(*asked) and "kanban" in REGISTRY_HYGIENE_BLOCKED_TOOLSETS
    assert not [verb for verb in (*_SENDS, *DEVICE_VERBS) if verb.startswith(("kanban.", "worker."))]
