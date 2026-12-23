"""``runtime.channel.message``: what it refuses before any turn. Its turns: ``test_gateway_channel_on_the_session_owner.py``."""

from __future__ import annotations

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.messaging import gateway_channel
from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import (
    CALLER_DEVICE,
    DEVICE_KIND_CHANNEL,
    TIER_CONSOLE,
    TRANSPORT_GATEWAY,
    RpcCaller,
)
from agent_runtime.devices.serve_gateway_auth import mint_pairing_code
from tests.agent_runtime.placed_agent import placed_agent, qa_persona  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def switch_on(monkeypatch):
    from hermes_constants import get_hermes_home

    monkeypatch.setenv("HERMES_HEAD_HOME", str(get_hermes_home()))
    monkeypatch.setattr(gateway_channel, "external_access_on", lambda env=None: True)


def _channel(instance_id: str, device_id: str = "dev_bot_a") -> RpcCaller:
    return RpcCaller(kind=CALLER_DEVICE, transport=TRANSPORT_GATEWAY, device_id=device_id,
                     device_tier=TIER_CONSOLE, device_kind=DEVICE_KIND_CHANNEL, bound_instances=(instance_id,))


def _send(caller: RpcCaller, *, channel_key: str, text: str = "hello", turn: str, **extra) -> dict:
    params = {"channel_key": channel_key, "text": text, "turn_request_id": turn, **extra}
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": f"cm-{turn}", "method": "runtime.channel.message", "params": params},
        context=serve_rpc.RpcContext(caller=caller))


@pytest.mark.usefixtures("bound_device_scope")
def test_refusals_are_typed(placed_agent):
    instance = placed_agent["persona_instance_id"]
    device = RpcCaller(kind=CALLER_DEVICE, transport=TRANSPORT_GATEWAY, device_id="dev_phone",
                       device_tier=TIER_CONSOLE)
    assert _send(device, channel_key="k", turn="r-1")["error"]["data"]["reason"] == "channel_credential_required"
    caller = _channel(instance)
    assert _send(caller, channel_key="k", turn="r-2", persona_instance_id="personainst_other")[
        "error"]["data"]["reason"] == "channel_instance_not_bound"
    assert _send(caller, channel_key="k", turn="r-3", attachments=[{"x": 1}])[
        "error"]["data"]["reason"] == "channel_attachments_unsupported"
    assert _send(caller, channel_key="", turn="r-4")["error"]["data"]["reason"] == "invalid_params"


def test_a_client_scope_is_a_launcher_digest_or_refused():
    root = roots.store_root()
    phone = mint_pairing_code(root, name="phone", client_scope="Not-A-Digest")
    malformed = mint_pairing_code(root, name="bot", kind=DEVICE_KIND_CHANNEL,
                                  bound_instances=["personainst_x"], client_scope="Not-A-Digest")
    # A channel code with no account is refused (owner 2026-12-12).
    plain = mint_pairing_code(root, name="bot", kind=DEVICE_KIND_CHANNEL, bound_instances=["personainst_x"])
    assert (phone.reason, malformed.reason, plain.reason) == (
        "invalid_client_scope", "invalid_client_scope", "client_scope_required")
