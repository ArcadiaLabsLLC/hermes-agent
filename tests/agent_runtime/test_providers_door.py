"""The providers door's consumer effects that no other test pins (close-out, RT-PKG-MODEL-PROVIDERS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: a ``least_used`` pool picks by its stored usage counts
(``tests/agent/test_credential_pool.py::test_least_used_strategy_selects_lowest_count``,
``tests/agent/test_credential_pool_least_used_durability.py``); ``runtime.default_model.get`` and the
snapshot frame's ``runtime_default`` block are one function (``providers.runtime_default_summary``).
"""

from __future__ import annotations

import gc
from types import SimpleNamespace

from agent_runtime import provider_connections
from agent_runtime.serve import RpcContext, handle_request


def test_a_sign_in_with_no_serve_behind_the_call_is_refused_not_run():
    """Killing mutation: ``_signins_or_refuse`` answering ``context.provider_signins()`` without the None
    check -> the call raises inside the handler (``handler_failed``), not ``service_unavailable``, red."""
    reply = handle_request({"jsonrpc": "2.0", "id": "s", "method": "runtime.provider.signin.begin",
                            "params": {"provider": "openai-codex"}}, RpcContext())
    assert reply["error"]["data"]["reason"] == "service_unavailable"


class _Actor:
    __slots__ = ("__weakref__",)


def test_a_new_actor_at_a_dead_actors_address_reads_no_stale_idle_target(monkeypatch):
    """Killing mutation: key ``_IDLE_TARGETS`` by ``id(agent)`` in a plain dict -> the new actor rides
    the dead one's connection (the HEAD goes to the stale target), red."""
    from agent_runtime.provider_connections import idle_connection

    stale = SimpleNamespace(closed=False)
    heads = []
    monkeypatch.setattr(idle_connection, "head_once", lambda target, _receipt: heads.append(target) or "ok")
    monkeypatch.setattr(idle_connection, "resolve", lambda _agent: stale)
    first = _Actor()
    status = provider_connections.refresh_idle_connection(first)  # outside ``assert``: its rewrite would keep ``first``
    assert status == "ok"
    address = id(first)
    del first
    gc.collect()
    monkeypatch.setattr(idle_connection, "resolve", lambda _agent: "no_connection")
    crowd = [_Actor() for _ in range(4096)]  # one of them takes the dead actor's freed address
    second = next(actor for actor in crowd if id(actor) == address)
    assert provider_connections.refresh_idle_connection(second) == "no_connection"
    assert heads == [stale]
