"""D1.07 S1 — ``peer.agent_chat.cancel``, the execute's Stop, answered by the install running the turn.

Which install may stop which running turn is
``test_paired_requests_on_the_session_owner``. Here: who may ask at all.
"""

from __future__ import annotations
from agent_runtime import rpc_methods  # noqa: E402

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_methods import PEER_METHOD_ALLOWLIST
from agent_runtime.vocabulary import CALLER_PEER, TIER_CONSOLE, RpcCaller, STDIO_OWNER
from agent_runtime.turn_requests import PEER_CHAT_CANCEL_METHOD
from agent_runtime.serve_methods.serve_rpc import method_tier

pytestmark = pytest.mark.usefixtures("paired_installs")

PEER_A = RpcCaller(
    kind=CALLER_PEER, transport="gateway", peer_install_id="install-a", connection_key="k1"
)
DISPATCH_ID = "dispatch-abc123"


def _cancel(caller=PEER_A, *, params=None):
    return serve_rpc.handle_request(
        {
            "jsonrpc": "2.0",
            "id": "c1",
            "method": PEER_CHAT_CANCEL_METHOD,
            "params": {"dispatch_id": DISPATCH_ID, "reason": "operator_stop"} if params is None else params,
        },
        serve_rpc.RpcContext(caller=caller),
    )


def test_the_verb_is_registered_allowlisted_and_declares_console():
    manifest = serve_rpc.manifest()

    assert PEER_CHAT_CANCEL_METHOD in manifest["methods"]
    assert method_tier(PEER_CHAT_CANCEL_METHOD) == TIER_CONSOLE
    assert PEER_CHAT_CANCEL_METHOD in PEER_METHOD_ALLOWLIST


def test_an_unknown_dispatch_is_not_running():
    assert _cancel()["result"]["outcome"] == "not_running"


def test_a_non_peer_caller_is_refused_with_its_own_reason():
    assert _cancel(STDIO_OWNER)["error"]["data"]["reason"] == rpc_methods.peer.PEER_CHAT_NOT_A_PEER_REASON


def test_a_missing_dispatch_id_is_refused_out_loud():
    assert _cancel(params={"reason": "x"})["error"]["data"]["reason"] == "dispatch_id_required"
