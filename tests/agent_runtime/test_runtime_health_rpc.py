"""``runtime.health`` — the ``harness health`` block, one implementation, two doors."""

from __future__ import annotations


from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve_methods import ERR_INVALID_PARAMS
from agent_runtime.serve_methods.serve_rpc import method_tier


def _rpc(params=None):
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "h", "method": "runtime.health", "params": params or {}})


def test_the_result_is_the_block_harness_status_carries_by_shape():
    result = _rpc()["result"]
    assert set(result) >= {
        "ok", "interpreter", "runtime_root", "hermes_home", "hermes_profile",
        "required_packages", "package_available", "issues",
    }
    assert result["ok"] is (not result["issues"])


def test_parameters_are_a_typed_refusal():
    reply = _rpc({"persona_id": "dev"})
    assert reply["error"]["code"] == ERR_INVALID_PARAMS
    assert reply["error"]["data"]["reason"] == "unexpected_params"


def test_it_is_advertised_at_the_read_tier():
    manifest = serve_rpc.manifest()
    assert "runtime.health" in manifest["methods"]
    assert method_tier("runtime.health") == TIER_READ
