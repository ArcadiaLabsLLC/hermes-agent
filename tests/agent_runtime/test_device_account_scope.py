"""A paired device acts only as the account its pairing bound, on every verb.

Row ``RT-PKG-EVERY-CALL-THAT-NAMES-AN-ACCOUNT-IS-CHECKED-AGAINST-THE-ACCOUNT-THE-CALLER-PAIRED-WITH``: the
rule is ``conversation_owner.checked_client_scope``; the serve dispatcher reads a device's bound scope off
the device store (``serve_rpc.caller_scope.caller_client_scope``) and hands the checked scope down in
``params``. A same-install caller acts as the scope it names, unchanged.
"""

from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.serve.rpc.serve_rpc import caller_scope
from agent_runtime.serve import ERR_CONFLICT, RpcContext
from agent_runtime.serve import _METHODS, ensure_lazy_families
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests._downstream.state_db_scope import session_ids
from tests.agent_runtime.test_chat_verbs_rpc import OTHER_SCOPE, OWNER_SCOPE, _scoped_chat, chat_db  # noqa: F401
from tests.agent_runtime.test_serve_gateway_lane import gateway_on  # noqa: F401

CHAT_VERBS = (
    "runtime.chat.message",
    "runtime.chat.steer",
    "runtime.persona.instance.open_chat",
    "runtime.chat.clarify.dismiss",
    "runtime.chat.turn.resolve",
    "runtime.persona.chat.delete",
    "runtime.lens.seal",
)


def _device(monkeypatch, bound: str | None) -> RpcContext:
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", bound))
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="console"))


def _call(method: str, params: dict, context: RpcContext) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)


def _delete(instance, context: RpcContext, **params) -> dict:
    return _call("runtime.persona.chat.delete",
                 {"session_id": instance.default_chat_session_id, "persona_instance_id": instance.id, **params}, context)


@pytest.mark.parametrize("method", CHAT_VERBS)
def test_a_device_naming_another_account_is_refused_before_the_verb_runs(monkeypatch, method):
    """Kill-mutation: return ``requested`` for a device in ``checked_client_scope`` -> the verb runs, red."""
    ensure_lazy_families()
    reached: list[dict] = []
    monkeypatch.setitem(_METHODS, method, lambda rid, params, context=None: reached.append(params) or {})
    error = _call(method, {"session_id": "s", "client_scope": OTHER_SCOPE}, _device(monkeypatch, OWNER_SCOPE))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "device_account_mismatch"
    assert reached == []


def test_a_device_naming_no_account_acts_as_its_bound_one(chat_db, monkeypatch):
    """Kill-mutation: drop the dispatcher's ``_authenticated_request`` step -> the device deletes another
    account's chat as the unscoped operator, red."""
    others = _scoped_chat(chat_db, OTHER_SCOPE)
    error = _delete(others, _device(monkeypatch, OWNER_SCOPE))["error"]
    assert error["data"]["reason"] == "conversation_owner_changed"
    assert others.default_chat_session_id in session_ids(chat_db)
    own = _scoped_chat(chat_db, OWNER_SCOPE)
    assert _delete(own, _device(monkeypatch, OWNER_SCOPE))["result"]["deleted_session"] is True


@pytest.mark.parametrize("named", [{}, {"client_scope": OTHER_SCOPE}])
def test_a_device_whose_pairing_bound_no_account_is_refused_every_call(chat_db, monkeypatch, named):
    """Owner 2026-12-12: "refused, safe security practice". Kill-mutation: return ``requested`` when
    ``bound_scope is None`` in ``checked_client_scope`` -> the device deletes as the operator, red."""
    others = _scoped_chat(chat_db, OTHER_SCOPE)
    error = _delete(others, _device(monkeypatch, None), **named)["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "device_account_unbound"
    assert others.default_chat_session_id in session_ids(chat_db)


def test_a_same_install_caller_acts_as_the_account_it_names(chat_db):
    """Kill-mutation: hold every caller to the device rule (the dispatcher's ``CALLER_DEVICE`` test and
    ``caller_client_scope``'s non-device arm both dropped) -> refused ``device_account_unbound``, red."""
    console = RpcContext(caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="c", transport="socket"))
    others = _scoped_chat(chat_db, OTHER_SCOPE)
    assert _delete(others, console, client_scope=OTHER_SCOPE)["result"]["deleted_session"] is True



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
