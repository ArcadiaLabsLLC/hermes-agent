"""The lean chat and identity reads refuse a parameter they do not know."""

from __future__ import annotations

import pytest

from agent_runtime.serve_methods import serve_rpc

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


@pytest.mark.parametrize(
    "method,params",
    [
        ("runtime.persona.chat.get", {"session_id": 7}),
        ("runtime.persona.chat.get", {"session_id": " "}),
        ("runtime.persona.chat.get", {"session_id": "s", "workspace_id": "w"}),
        ("runtime.persona.instance.resolve", {"persona_instance_ids": "personainst_x"}),
        ("runtime.persona.instance.resolve", {"persona_instance_ids": []}),
    ],
)
def test_a_lean_call_refuses_a_bad_param(method, params):
    """KILLING MUTATION (seen red): ``_id_param``'s type arm dropped (``7`` reads as an id)."""

    reply = _call(method, params)
    assert reply["error"]["code"] == -32602
    assert reply["error"]["data"]["reason"] == "invalid_params"
