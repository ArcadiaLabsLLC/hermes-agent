"""The providers door's consumer effects that no other test pins (close-out, RT-PKG-MODEL-PROVIDERS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: a ``least_used`` pool picks by its stored usage counts
(``tests/agent/test_credential_pool.py::test_least_used_strategy_selects_lowest_count``,
``tests/agent/test_credential_pool_least_used_durability.py``); ``runtime.default_model.get`` and the
snapshot frame's ``runtime_default`` block are one function (``providers.runtime_default_summary``).
"""

from __future__ import annotations

from agent_runtime.serve_methods import RpcContext, handle_request


def test_a_sign_in_with_no_serve_behind_the_call_is_refused_not_run():
    """Killing mutation: ``_signins_or_refuse`` answering ``context.provider_signins()`` without the None
    check -> the call raises inside the handler (``handler_failed``), not ``service_unavailable``, red."""
    reply = handle_request({"jsonrpc": "2.0", "id": "s", "method": "runtime.provider.signin.begin",
                            "params": {"provider": "openai-codex"}}, RpcContext())
    assert reply["error"]["data"]["reason"] == "service_unavailable"
