"""A paired device acts only as the account its pairing bound, on every verb.

Row ``RT-PKG-EVERY-CALL-THAT-NAMES-AN-ACCOUNT-IS-CHECKED-AGAINST-THE-ACCOUNT-THE-CALLER-PAIRED-WITH``: the
rule is ``conversation_owner.checked_client_scope``; the serve dispatcher reads a device's bound scope off
the device store (``serve_rpc.caller_scope.caller_client_scope``) and hands the checked scope down in
``params``. A same-install caller acts as the scope it names, unchanged. Over its chat link to the session owner a
device is held to the same account by ``DeviceGate`` (``test_device_chat_link``).
"""

from __future__ import annotations

import json
from contextlib import closing
from types import SimpleNamespace

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.serve_methods import ERR_CONFLICT, RpcContext
from agent_runtime.serve_methods import _METHODS, ensure_lazy_families
from agent_runtime.upstream_doors import session_record_row
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests.agent_runtime.chat_seed import chat_store, fixture, stored_chat
from tests.agent_runtime.test_serve_gateway_lane import gateway_on  # noqa: F401

OWNER_SCOPE, OTHER_SCOPE = "a" * 64, "b" * 64
RULE_SET = "runtime.persona.chat.rule.set"
CHAT_VERBS = (
    "runtime.persona.chat.get",
    RULE_SET,
    "runtime.chat.goal.set",
    "runtime.operator.conversation.skills",
    "runtime.media.get",
    "runtime.lens.seal",
)


def _device(monkeypatch, bound: str | None) -> RpcContext:
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", bound))
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="console"))


def _call(method: str, params: dict, context: RpcContext) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)


def _change(chat: str, context: RpcContext, **params) -> dict:
    return _call(RULE_SET, {"session_id": chat, "text": "Cite sources.", "expected_revision": 0, **params}, context)


@pytest.fixture
def chats(tmp_path, monkeypatch):
    """``{account: its chat}``, and what each chat's standing rule says."""
    fixture(tmp_path / "home", monkeypatch, "Amelia")
    with closing(chat_store()) as db:
        ids = {scope: stored_chat(db, f"persona_chat_personainst_builder_{scope[:12]}", "builder", client_scope=scope)
               for scope in (OWNER_SCOPE, OTHER_SCOPE)}

        def rule(chat):
            return (json.loads(session_record_row(db, chat)["model_config"]).get("standing_rule") or {}).get("text")

        yield SimpleNamespace(own=ids[OWNER_SCOPE], others=ids[OTHER_SCOPE], rule=rule)


@pytest.mark.parametrize("method", CHAT_VERBS)
def test_a_device_naming_another_account_is_refused_before_the_verb_runs(monkeypatch, method):
    """Kill-mutation: return ``requested`` for a device in ``checked_client_scope`` -> the verb runs, red."""
    ensure_lazy_families()
    reached: list[dict] = []
    monkeypatch.setitem(_METHODS, method, lambda rid, params, context=None: reached.append(params) or {})
    error = _call(method, {"session_id": "s", "client_scope": OTHER_SCOPE}, _device(monkeypatch, OWNER_SCOPE))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "device_account_mismatch"
    assert reached == []


def test_a_device_naming_no_account_acts_as_its_bound_one(chats, monkeypatch):
    """Kill-mutation: drop the dispatcher's ``_authenticated_request`` step -> the device changes another
    account's chat as the unscoped operator, red."""
    device = _device(monkeypatch, OWNER_SCOPE)
    assert _change(chats.others, device)["error"]["data"]["reason"] == "conversation_owner_changed"
    assert chats.rule(chats.others) is None
    assert "result" in _change(chats.own, device)


@pytest.mark.parametrize("named", [{}, {"client_scope": OTHER_SCOPE}])
def test_a_device_whose_pairing_bound_no_account_is_refused_every_call(chats, monkeypatch, named):
    """Owner 2026-12-12: "refused, safe security practice". Kill-mutation: return ``requested`` when
    ``bound_scope is None`` in ``checked_client_scope`` -> the device writes as the operator, red."""
    error = _change(chats.others, _device(monkeypatch, None), **named)["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "device_account_unbound"
    assert chats.rule(chats.others) is None


def test_a_same_install_caller_acts_as_the_account_it_names(chats):
    """Kill-mutation: hold every caller to the device rule (the dispatcher's ``CALLER_DEVICE`` test and
    ``caller_client_scope``'s non-device arm both dropped) -> refused ``device_account_unbound``, red."""
    console = RpcContext(caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="c", transport="socket"))
    assert _change(chats.others, console, client_scope=OWNER_SCOPE)["error"]["data"]["reason"] == "conversation_owner_changed"
    assert "result" in _change(chats.others, console, client_scope=OTHER_SCOPE)


def test_a_device_whose_pairing_bound_no_account_is_told_so_at_hello(gateway_on):
    """Kill-mutation: drop the ``client_scope is None`` arm in ``serve_gateway_credentials.admitted_device``
    -> hello_ok, red."""
    from agent_runtime.devices.hello_address import hello_fields
    from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code
    from agent_runtime.install_roots import roots
    from tests.agent_runtime.test_serve_gateway_lane import device_client, running_serve

    from agent_runtime.devices.serve_gateway_auth.store import read_devices, write_devices

    root = roots.store_root()
    # No code mints an unbound device any more (``pairing._account_scope_refusal``); a row left from
    # before that rule is written by hand, and hello still refuses it.
    unbound = redeem_pairing_code(root, mint_pairing_code(root, name="old phone", client_scope=OTHER_SCOPE).code,
                                  **hello_fields())
    rows = read_devices(root)
    rows[unbound.device_id].pop("client_scope")
    write_devices(root, rows)
    bound = redeem_pairing_code(root, mint_pairing_code(root, name="phone", client_scope=OWNER_SCOPE).code,
                                **hello_fields())
    with running_serve() as handle:
        with device_client(handle, unbound) as (_connection, reply):
            assert (reply["event"], reply["reason"]) == ("hello_rejected", "device_account_unbound"), reply
        with device_client(handle, bound) as (_connection, reply):
            assert reply["event"] == "hello_ok", reply


def test_a_channel_credential_is_minted_only_for_an_account(isolate_agent_runtime_root):
    """Owner 2026-12-12: "for ours we should also require it to go through the accounts namespace or
    originate from it". Kill-mutation: drop ``_account_scope_refusal`` from ``mint_pairing_code`` -> red."""
    from agent_runtime.devices.serve_gateway_auth import mint_pairing_code
    from agent_runtime.install_roots import roots
    from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL

    refused = mint_pairing_code(roots.store_root(), name="bot", kind=DEVICE_KIND_CHANNEL, bound_instances=["personainst_x"])
    assert refused.reason == "client_scope_required"
