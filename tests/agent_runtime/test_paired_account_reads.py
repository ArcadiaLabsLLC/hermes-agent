"""The account's own phone reads the shared workspaces its computer holds, as the computer does (owner ruling
2026-12-21: a phone and a desktop reach a namespace by the same path).

Row RT-FU-YOUR-OWN-PAIRED-DEVICE-SEES-THE-SHARED-WORKSPACES-YOUR-COMPUTER-HOLDS. No case here supplies a realm
credential, since the serve Eternia starts holds none. Anyone the pairing does not prove to be on the namespace's own
account is told what a missing workspace tells, and no list that left one out unasked says it is complete.
"""

from __future__ import annotations

import json
import types

import pytest

from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_LOCAL_CONSOLE, COMPUTER_GRANT_ACCOUNT, RpcCaller
from tests.agent_runtime.realm_reviews import reviewed
from tests.agent_runtime.test_paired_account_writes import (  # noqa: F401 - the fixtures
    ACCOUNT, _in_namespace, _paired, _rename, account)
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - the fixtures
    MEMBER, STRANGER, TEAM, _blind, _single_reads, dev_persona, qa_persona, world)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE

LISTS = ("runtime.workspace.list", "runtime.realm.list", "runtime.persona.instance.list",
         "runtime.operator.channel.list", "runtime.persona.list")
#: The lists above that say whether they are complete.
SAYS_COMPLETE = ("runtime.workspace.list", "runtime.realm.list", "runtime.operator.channel.list",
                 "runtime.persona.list")


def _ask(context, method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method,
                                     "params": reviewed(method, params)}, context)


def _console(**more):
    return RpcContext(connection_key="con", caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE), **more)


def _computer(live):
    binding = types.SimpleNamespace(scope_for=lambda computer, grant: MEMBER, current=lambda: live["now"])
    return RpcContext(connection_key="pc", computer_binding=binding, caller=RpcCaller(
        kind=CALLER_COMPUTER, computer_id="pc", computer_grant=COMPUTER_GRANT_ACCOUNT, transport="gateway"))


def _sees_all(world, context, **more):  # noqa: F811
    for method, about, nothing in _single_reads(world):
        frame, missing = _ask(context, method, **about, **more), _ask(context, method, **nothing, **more)
        asked = [value for value in (*about.values(), *nothing.values()) if isinstance(value, str)]
        assert _blind(frame, *asked) != _blind(missing, *asked), (method, frame)
    for method in LISTS:
        answer = _ask(context, method, **more)["result"]
        named = world["realm"] if method == "runtime.realm.list" else world["team"]
        assert (TEAM if method == "runtime.workspace.list" else named) in json.dumps(answer), method
        assert answer.get("complete", True) is True, method
    steering = _ask(context, "runtime.persona.instance.steering", workspace_id=WORKSPACE, **more)["result"]
    assert steering["complete"] is True and world["team"] in json.dumps(steering)


def _sees_none(world, context):  # noqa: F811
    for method, about, nothing in _single_reads(world):
        frame, missing = _ask(context, method, **about), _ask(context, method, **nothing)
        asked = [value for value in (*about.values(), *nothing.values()) if isinstance(value, str)]
        asked += [world["team"], world["loose"], world["alias"], "personainst_ghost", "persona_personainst_ghost"]
        assert _blind(frame, *asked) == _blind(missing, *asked), method
    for method in LISTS:
        answer = _ask(context, method)["result"]
        assert not any(name in json.dumps(answer) for name in (TEAM, world["team"], world["realm"])), method
        if method in SAYS_COMPLETE:
            assert answer["complete"] is False, method
    steering = _ask(context, "runtime.persona.instance.steering", workspace_id=WORKSPACE)["result"]
    assert (steering["complete"], steering["reason"]) == (False, "membership_unproven")
    assert WORKSPACE in json.dumps(_ask(context, "runtime.workspace.list"))
    # A parent left out that way is no failure of the local agent's own read.
    assert "error" not in _ask(context, "runtime.persona.instance.detail", instance_id=world["local"])


@pytest.mark.parametrize("namespace", [ACCOUNT, ACCOUNT + "-dev"])
def test_the_accounts_own_phone_lists_opens_and_changes_a_shared_workspace(account, monkeypatch, namespace):  # noqa: F811
    _in_namespace(monkeypatch, namespace)
    phone = _paired(MEMBER)
    _sees_all(account, phone)
    assert _rename(phone)["result"]["name"] == "Mine"
    # This computer's own console naming that account is the same account, by the same rule.
    _sees_all(account, _console(), client_scope=MEMBER)


def test_a_computer_on_the_phones_account_sees_them_while_its_grant_is_current(account):  # noqa: F811
    live = {"now": True}
    computer = _computer(live)
    _sees_all(account, computer)
    live["now"] = False
    assert "error" in _ask(computer, "runtime.workspace.get", workspace_id=TEAM)


@pytest.mark.parametrize("who", ["another account", "a typed code", "the base root", "a profile", "two accounts"])
def test_anyone_not_proven_on_it_is_told_nothing_and_no_list_says_complete(account, monkeypatch, who):  # noqa: F811
    if who == "a typed code":
        context = _paired(MEMBER, introduced=False)
    elif who == "another account":
        _paired(MEMBER)
        context = _paired(STRANGER, introduced=False, device="acctdev_other")
    else:
        context = _paired(MEMBER)
    if who == "two accounts":
        _paired(STRANGER, device="acctdev_other")
    if who in ("the base root", "a profile"):
        _in_namespace(monkeypatch, "base" if who == "the base root" else "stagec-smoke")
    _sees_none(account, context)
    assert _rename(context)["error"]["data"]["reason"] == "not_found"


def test_a_typed_code_naming_the_same_account_beside_the_real_phone_proves_nothing(account):  # noqa: F811
    phone, typed = _paired(MEMBER), _paired(MEMBER, introduced=False)
    _sees_none(account, typed)
    _sees_all(account, phone)


def test_the_console_naming_another_account_answers_by_it(account):  # noqa: F811
    _paired(MEMBER)
    listed = _ask(_console(), "runtime.workspace.list", client_scope=STRANGER)["result"]
    assert TEAM not in json.dumps(listed) and listed["complete"] is False


def test_the_own_account_changes_no_local_workspaces_content(account):  # noqa: F811
    """Its agent files and flow charts stay this computer's operator's (owner ruling 2026-12-18)."""

    from agent_runtime.workspace_access import Access, AccessCheck, AccessReader, Intent

    mine = AccessReader(MEMBER, False, True)
    answers = {intent: [AccessCheck(mine, intent=intent).workspace(item) for item in (WORKSPACE, TEAM)]
               for intent in Intent}
    # A run in the shared one waits until its right to publish is known (``test_known_rights``).
    assert answers == {Intent.READ: [Access.ALLOWED] * 2, Intent.RUN: [Access.ALLOWED, Access.UNKNOWN],
                       Intent.WRITE: [Access.DENIED, Access.ALLOWED]}


def test_the_phones_chat_link_reaches_the_shared_workspaces_agents(account, monkeypatch):  # noqa: F811
    """The chat link's gate asks the same rule with the same proof."""

    import agent_runtime.agents
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.serve_process.gateway_gate import DeviceGate, _Refused

    team = PersonaInstanceStore().get(account["team"])
    monkeypatch.setattr(agent_runtime.agents, "profile_seats", lambda _home: [team], raising=False)
    phone, typed = _paired(MEMBER), _paired(MEMBER, introduced=False)
    assert DeviceGate(phone.caller)._agent("dev")[1] == [team]
    with pytest.raises(_Refused, match="profile_not_available"):
        DeviceGate(typed.caller)._agent("dev")


def test_the_console_naming_its_account_needs_no_device_ever_paired(account, monkeypatch):  # noqa: F811
    """The console is who introduces devices, so an introduction would prove nothing it cannot say itself."""

    from agent_runtime.devices import list_devices, peer_store_root

    assert list_devices(peer_store_root()) == []
    _sees_all(account, _console(), client_scope=MEMBER)
    typed = _paired(MEMBER, introduced=False)  # its account is what a code states: that proves nothing still
    _sees_none(account, typed)
    _sees_all(account, _console(), client_scope=MEMBER)
    for namespace in ("base", "stagec-smoke"):
        _in_namespace(monkeypatch, namespace)
        assert _ask(_console(), "runtime.workspace.get", workspace_id=TEAM,
                    client_scope=MEMBER)["error"]["data"]["reason"] == "not_found"


def test_the_console_in_a_namespace_of_two_accounts_answers_by_neither(account):  # noqa: F811
    _paired(MEMBER)
    _paired(STRANGER, device="acctdev_other")
    for named in (MEMBER, STRANGER):
        assert _ask(_console(), "runtime.workspace.get", workspace_id=TEAM,
                    client_scope=named)["error"]["data"]["reason"] == "not_found"


def test_a_typed_code_brings_no_shared_agent_into_its_own_room(account, monkeypatch):  # noqa: F811
    """An invitation runs later as the room's owner, which the typed code only states."""

    from agent_runtime.discussions import NativeContext
    from agent_runtime.discussions.run_rpc import execute_run
    from agent_runtime.discussions.run_values import DiscussionError
    from agent_runtime.install_roots import roots
    from agent_runtime.workspace_access import AccessReader
    from hermes_constants import get_hermes_home

    context = NativeContext(roots.store_root(), get_hermes_home(), "install_A")
    monkeypatch.setattr(NativeContext, "resolve_room", lambda self, ref, workspace_id, *, visible: self._refuse(
        ref, visible), raising=False)

    def refuse(self, ref, visible):
        if TEAM not in visible:
            raise DiscussionError("scope_denied")

    monkeypatch.setattr(NativeContext, "_refuse", refuse, raising=False)
    room = {"table_id": None, "owner_scope": MEMBER}
    service = types.SimpleNamespace(context=context, runs=types.SimpleNamespace(get=lambda *_: room),
                                    command=lambda *_a, **_k: "sent")
    params = {"run_id": "r", "workspace_id": WORKSPACE, "client_scope": MEMBER, "idempotency_key": "k",
              "expect_revision": 1, "participant": {"install_id": "install_A", "instance_id": account["team"]}}

    def invite(own):
        return execute_run(service, "invite", params, "actor", account_access=True, granted=lambda: True,
                           reader=AccessReader(MEMBER, False, own))

    assert invite(True) == "sent"
    with pytest.raises(DiscussionError, match="scope denied"):
        invite(False)
