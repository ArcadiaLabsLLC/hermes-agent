"""The office push without the frame: ``runtime.office.subscribe``, then an office write, then one
``runtime.office.patch`` ``{workspace_id}`` to that workspace's subscribers only (row
RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL)."""

from __future__ import annotations

import pytest

from agent_runtime.serve import OFFICE_SUBSCRIPTIONS, serve_rpc
from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext
from tests.agent_runtime.office_seed import seed_workspace_record

WATCHED = "ws_office_push_watched"
OTHER = "ws_office_push_other"
QA_INSTANCE = "personainst_qa_agent_9c8a382f"


@pytest.fixture(autouse=True)
def _released():
    yield
    for key in ("conn-a", "conn-b"):
        OFFICE_SUBSCRIPTIONS.release(key)


def _actor(x: float) -> dict:
    return {
        "persona_id": "qa",
        "persona_instance_id": QA_INSTANCE,
        "items": [{"item_id": QA_INSTANCE, "kind": "agent", "persona_id": "qa", "position": [x, 2.0], "scale": 1.0}],
    }


def _seed(store, workspace_id: str) -> None:
    seed_workspace_record(workspace_id)
    store.ensure_surface(workspace_id, created_by="seed")
    store.upsert_actor_outcome(workspace_id, _actor(1.0), updated_by="seed")


def _subscribe(workspace_id: str, key: str, sent: list, **extra) -> dict:
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "s", "method": "runtime.office.subscribe",
         "params": {"workspace_id": workspace_id, **extra}},
        RpcContext(emit=sent.append, connection_key=key),
    )


def test_an_office_write_pushes_one_patch_to_its_workspaces_subscriber_only():
    from agent_runtime.office import OfficeStore

    store = OfficeStore()
    _seed(store, WATCHED)
    _seed(store, OTHER)
    watched, other = [], []
    reply = _subscribe(WATCHED, "conn-a", watched, fold_entities=["office_actor", "incident"])
    assert reply["result"]["workspace_id"] == WATCHED
    assert reply["result"]["fold_entities"] == ["incident", "office_actor"]
    assert reply["result"]["replaced"] is False
    assert _subscribe(OTHER, "conn-b", other)["result"]["fold_entities"] == []

    # The write ``runtime.office.upsert`` makes.
    store.upsert_actor_outcome(WATCHED, _actor(5.0), updated_by="operator")

    assert watched == [{"jsonrpc": "2.0", "method": "runtime.office.patch", "params": {"workspace_id": WATCHED}}]
    assert other == []
