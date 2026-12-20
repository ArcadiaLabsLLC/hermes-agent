"""Exact agent identity at the RPC door. A list row or an alias is never sufficient proof."""

import json

import pytest

from agent_runtime.agents import PersonaInstanceStore, persona_instance_aliases_path
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.serve import serve_rpc
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace, qa_persona
from agent_runtime.agents.identity.persona_assignments.steering import set_parents


def _call(**params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 7, "method": "runtime.persona.instance.resolve",
                                     "params": params})


def _resolve(installation, *targets, **params):
    reply = _call(install_id=installation, targets=list(targets), **params)
    assert "error" not in reply, reply
    return reply["result"]["resolutions"]


@pytest.fixture
def installation(qa_persona):
    _seed_workspace()
    return ensure_install_identity(roots.store_root()).install_id


def _seat(suffix, **options):
    return PersonaInstanceStore().add_instance(persona_id="qa", placement_id=f"qa_agent_{suffix}",
                                               workspace_id=WORKSPACE, **options).id


def test_placement_requires_a_live_actor_and_never_borrows_a_sibling(installation):
    office = _seed_workspace()
    seat = _seat(1, client_scope="a" * 64)
    for suffix in range(2, 8):
        _seat(suffix)
    target = {"kind": "placement", "workspace_id": WORKSPACE, "placement_id": "qa_agent_1"}
    assert _resolve(installation, target)[0]["reason"] == "placement_not_found"
    office.upsert_actor(WORKSPACE, {"persona_id": "qa", "persona_instance_id": seat,
                                   "items": [{"item_id": seat, "kind": "agent", "persona_id": "qa",
                                              "position": [1.0, 2.0]}]}, updated_by="operator")
    row = _resolve(installation, target, client_scope="b" * 64)[0]
    assert row["status"] == "resolved", row
    assert row["target"]["persona_instance_id"] == row["instance"]["persona_instance_id"] == seat
    assert row["instance"]["loaded_chat_session_id"] is None
    assert _resolve(installation, target, client_scope="a" * 64)[0]["instance"]["loaded_chat_session_id"]
    office.archive_actors_for_instance(seat)
    assert _resolve(installation, target)[0]["reason"] == "placement_not_found"


def test_child_requires_its_actual_steering_edge(installation):
    leads = [_seat(1), _seat(2)]
    seat = _seat(3)
    set_parents(PersonaInstanceStore(), seat, leads)
    target = {"kind": "child", "workspace_id": WORKSPACE, "persona_instance_id": seat, "parent_instance_id": leads[1]}
    row, wrong, stale = _resolve(installation, target, dict(target, parent_instance_id=seat),
                                  dict(target, flow_graph_id="not-a-chart"))
    assert row["status"] == "resolved", row
    assert row["target"]["persona_instance_id"] == seat
    assert [edge["persona_instance_id"] for edge in row["parents"]] == leads
    assert wrong["reason"] == stale["reason"] == "child_not_found"


def test_alias_cycles_and_ambiguous_rows_do_not_choose_a_winner(installation):
    seat, other = _seat(1), _seat(2)
    aliases = persona_instance_aliases_path()
    aliases.write_text(json.dumps({"x": "y", "y": "x", "a": "b", "b": seat}), encoding="utf-8")
    request = {"kind": "instance", "persona_instance_id": "a"}
    rows = _resolve(installation, request, dict(request, persona_instance_id="x"), request,
                    dict(request, persona_instance_id="not_a_real_instance"))
    assert [r["index"] for r in rows] == [0, 1, 2, 3]
    assert [r["status"] for r in rows] == ["resolved", "ambiguous", "resolved", "missing"]
    assert rows[0]["target"]["persona_instance_id"] == seat
    aliases.write_text(json.dumps({other: seat}), encoding="utf-8")
    assert _resolve(installation, dict(request, persona_instance_id=seat))[0]["status"] == "ambiguous"
    aliases.write_text("{", encoding="utf-8")
    assert _resolve(installation, dict(request, persona_instance_id=seat))[0]["status"] == "unavailable"


def test_exact_batch_is_exclusive_scoped_and_redacted(installation):
    seat = _seat(1)
    request = {"kind": "instance", "persona_instance_id": seat}
    assert _call(persona_instance_ids=["unknown"])["result"] == {"canonical": {"unknown": "unknown"}}
    for extra in ({"persona_instance_ids": [seat]}, {"client_scope": "broken"}, {"unknown": 3}):
        assert _call(install_id=installation, targets=[request], **extra)["error"]["code"] == -32602
    for bad in ([], [request] * 201, [dict(request, unknown="oops")], [{"kind": "instance"}], [None]):
        assert _call(install_id=installation, targets=bad)["error"]["code"] == -32602
    for result in (_resolve("another", request), _resolve(installation, dict(request, persona_id="dev")),
                   _resolve(installation, dict(request, workspace_id="another"))):
        assert result[0]["status"] == "denied"
        assert result[0]["parents"] == [] and result[0]["instance"] is None and result[0]["target"] is None
