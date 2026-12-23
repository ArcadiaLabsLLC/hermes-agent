"""A public turn (a peer's, a channel's) asks you before it manages agents or reads the serve's secrets, through
upstream's guard; your own turns, from this machine or any of your paired devices, are not held.

Row ``RT-PKG-A-REMOTE-REQUESTERS-AGENT-MANAGEMENT-AND-SECRET-READS-ASK-YOU-FIRST`` and the owner's 2026-12-20 ruling
(your signed-in devices are you; public access is its own feature): driven through the real
``pre_tool_call`` chain (the eternia-harness plugin's hook in a plugin manager) into ``approval.gate``, with the CLI
approval prompt standing in for you.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

import hermes_cli.plugins as plugins_mod
from agent_runtime.serve_methods import TurnRequesters
from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE, CALLER_PEER, LOCAL_CONSOLE, RpcCaller

_PEER = RpcCaller(kind=CALLER_PEER, transport="gateway", peer_install_id="other")
_CHANNEL = RpcCaller(kind=CALLER_DEVICE, transport="gateway", device_id="bot", device_tier="console",
                     device_kind="channel", bound_instances=("personainst_qa",))
_PHONE = RpcCaller(kind=CALLER_DEVICE, transport="gateway", device_id="phone", device_tier="console",
                   device_kind="device")
_ACCOUNT_COMPUTER = RpcCaller(kind=CALLER_COMPUTER, transport="reverse", computer_id="desk", computer_grant="account")
_CREATE = "hermes harness persona instance create --persona qa --workspace seed"


def _flagged_calls():
    from agent_runtime.install_roots import store_root

    return [("terminal", {"command": _CREATE}),
            ("terminal", {"command": f"cat {store_root()}/serve_auth_token"}),
            ("read_file", {"path": str(store_root() / "serve_auth_token")})]


@pytest.fixture
def ask_you(monkeypatch):
    """The plugin's hook in a live plugin manager, manual approvals, and a prompt that answers *answer*."""

    from approval import context as approval_context
    from approval import gate
    from hermes_cli.plugins import PluginContext, PluginManager, PluginManifest
    from tools.terminal_tool import set_approval_callback

    path = Path(__file__).resolve().parents[2] / "plugins" / "eternia-harness" / "__init__.py"
    spec = importlib.util.spec_from_file_location("_eternia_harness_remote_turn", path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    manager = PluginManager()
    manager._discovered = True
    PluginContext(PluginManifest(name="eternia-harness"), manager).register_hook("pre_tool_call", plugin.refuse_tool_call)
    monkeypatch.setattr(plugins_mod, "_plugin_manager", manager)
    monkeypatch.setattr(plugins_mod, "_delivery_manager", lambda: manager)
    monkeypatch.setattr(approval_context, "_get_approval_mode", lambda: "manual")
    monkeypatch.setenv("HERMES_INTERACTIVE", "1")
    for name in ("HERMES_YOLO_MODE", "HERMES_GATEWAY_SESSION", "HERMES_EXEC_ASK"):
        monkeypatch.delenv(name, raising=False)
    gate._session_approved.clear()
    asked: list[str] = []
    answer = {"choice": "once"}

    def prompt(command, description, **_):
        asked.append(description)
        return answer["choice"]

    set_approval_callback(prompt)
    yield asked, answer
    set_approval_callback(None)
    gate._session_approved.clear()


@pytest.mark.parametrize("requester", [_PEER, _CHANNEL], ids=["peer", "channel"])
def test_a_channel_or_peer_turn_is_still_held(ask_you, requester):
    # Mutations: return None instead of remote_turn_approval(...) at the end of the plugin's refuse_tool_call ->
    # nothing is asked, both red; drop the device_kind check in is_signed_in_user -> a channel reads as your own
    # device and runs unasked, the channel case red.
    asked, _ = ask_you
    with TurnRequesters().scope(requester):
        for tool, args in _flagged_calls():
            assert plugins_mod.resolve_pre_tool_block(tool, args) is None
    assert len(asked) == 3
    assert "change your agents" in asked[0] and "read the serve's secrets" in asked[1]


@pytest.mark.parametrize("requester", [_PHONE, _ACCOUNT_COMPUTER], ids=["paired-device", "account-computer"])
def test_a_paired_devices_turn_is_not_held(ask_you, requester):
    # Mutation: is_machine_owner in place of is_signed_in_user in turn_flags._remote_requester -> your phone's and
    # your account computer's turns are asked -> red.
    asked, _ = ask_you
    with TurnRequesters().scope(requester):
        for tool, args in _flagged_calls():
            assert plugins_mod.resolve_pre_tool_block(tool, args) is None
    assert asked == []


def test_a_denied_approval_refuses_the_call(ask_you):
    # Mutation: answer with {"action": "modify", ...} in _approve (tag the call instead of asking upstream's guard)
    # -> a "deny" still runs the command -> red.
    asked, answer = ask_you
    answer["choice"] = "deny"
    with TurnRequesters().scope(_PEER):
        for tool, args in _flagged_calls():
            assert plugins_mod.resolve_pre_tool_block(tool, args), (tool, args)
    assert len(asked) == 3


def test_the_operators_own_turn_is_not_held(ask_you):
    # Mutation: drop the is_machine_owner arm of is_signed_in_user -> your own console's turn is asked -> red.
    asked, _ = ask_you
    with TurnRequesters().scope(LOCAL_CONSOLE):
        for tool, args in _flagged_calls():
            assert plugins_mod.resolve_pre_tool_block(tool, args) is None
    for tool, args in _flagged_calls():  # the operator's shell, outside any serve turn
        assert plugins_mod.resolve_pre_tool_block(tool, args) is None
    with TurnRequesters().scope(_PEER):  # and a remote turn's ordinary command is not held either
        assert plugins_mod.resolve_pre_tool_block("terminal", {"command": "hermes harness persona list"}) is None
    assert asked == []


def test_a_lens_turn_is_held_unless_its_act_gate_judges_the_change(ask_you, monkeypatch):
    # Lens's act gate lets the call the owner approved through, once; the secret read beside it is still held.
    # Mutations: drop ``_lens_judges()`` from the agent rule -> the unarmed turn is not asked; hold it whatever the gate
    # says -> the approved change is asked; take ``terminal`` out of READ_ONLY_BLOCKS -> the gate never sees it.
    from types import SimpleNamespace

    from agent_runtime.chat_turn import turn_authority_scope
    from agent_runtime.lens import act
    from agent_runtime.vocabulary import LENS_CALLER

    asked, _ = ask_you
    change, *secrets = _flagged_calls()
    with turn_authority_scope(LENS_CALLER, ""):
        for tool, args in (change, *secrets):
            assert plugins_mod.resolve_pre_tool_block(tool, args) is None
        assert len(asked) == 3
        asked.clear()
        monkeypatch.setattr("agent_runtime.vocabulary.current_persona_turn_agent",
                            lambda: SimpleNamespace(_persona_chat_client_message_id="lens-1"))
        recorded = []
        monkeypatch.setattr(act, "record_action", lambda _store, **row: recorded.append(row) or {"action_id": "a"})
        turn = act.ActTurn(episode_id="e", monitor_id="m", turn_id="lens-1", actions=frozenset(), guidance="",
                           episode={}, preadmitted=(change[0], act.arguments_digest(change[1])))
        with act.armed_act_turn(turn):
            assert plugins_mod.resolve_pre_tool_block(*change) is None
            assert asked == [] and recorded[0]["why"] == act.WHY_OWNER_APPROVED
            assert "proposal" in plugins_mod.resolve_pre_tool_block(*change)  # the gate still judges the next one
            assert plugins_mod.resolve_pre_tool_block(*secrets[1]) is None
        assert len(asked) == 1 and "read the serve's secrets" in asked[0]
