"""Eternia reads a saved flow chart and who steers whom straight from Hermes, one call each.

Rows ``RT-PKG-ETERNIA-READS-A-SAVED-FLOW-CHART-BACK-WITH-ONE-CALL`` (``runtime.flow.get`` /
``runtime.flow.list``, console tier beside ``runtime.flow.apply``) and
``RT-PKG-ETERNIA-READS-WHICH-AGENT-STEERS-WHICH-WITH-ONE-CALL`` (``runtime.persona.instance.steering``,
read tier). Every call goes through ``serve_rpc.handle_request``, the serve's own dispatch.
"""

from __future__ import annotations

from agent_runtime.serve import serve_rpc
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace, dev_persona, qa_persona
from agent_runtime.agents.identity.persona_assignments.steering import add_parent

__all__ = ["dev_persona", "qa_persona"]


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


def _result(method: str, params: dict | None = None) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


def _agent(persona_id: str, name: str, workspace_id: str | None = WORKSPACE) -> str:
    params = {"persona_id": persona_id, "idempotency_key": name, "display_name": name}
    if workspace_id is not None:
        params["workspace_id"] = workspace_id
    return _result("runtime.agent.create", params)["persona_instance_id"]


def _chart(owner: str, *children: str) -> dict:
    nodes = [{"id": "n0", "agent": owner, "x": 0, "y": 0}]
    nodes += [{"id": f"n{i}", "agent": child, "x": i, "y": i} for i, child in enumerate(children, start=1)]
    edges = [{"from": "n0", "to": f"n{i}"} for i in range(1, len(children) + 1)]
    return {"graph_id": f"runtime:{owner}", "nodes": nodes, "edges": edges}


def test_a_chart_applied_from_one_console_reads_back_whole(qa_persona, dev_persona):
    """Mutation: answer ``{found: False}`` for every id in ``read_flow_chart`` -> red."""
    _seed_workspace()
    lead, dev = _agent("qa", "Lead"), _agent("dev", "Dev")
    chart = _chart(lead, dev)
    _result("runtime.flow.apply", {"expected_revision": None, "graph": chart})

    read = _result("runtime.flow.get", {"graph_id": f"runtime:{lead}"})
    assert read["found"] is True
    assert read["owner_instance_id"] == lead
    assert read["doc"]["nodes"] == chart["nodes"] and read["doc"]["edges"] == chart["edges"]
    assert read["updated_at"]

    miss = _result("runtime.flow.get", {"graph_id": "runtime:personainst_nobody"})
    assert miss == {"found": False, "graph_id": "runtime:personainst_nobody"}


def test_a_scoped_chart_list_names_only_charts_holding_the_agent(qa_persona, dev_persona):
    """Mutation: drop the ``instance_id`` filter in ``read_flow_chart_list`` -> the other lead's chart rides, red."""
    _seed_workspace()
    lead, other, dev, loner = (_agent("qa", "Lead"), _agent("qa", "Other Lead"), _agent("dev", "Dev"),
                               _agent("dev", "Loner"))
    _result("runtime.flow.apply", {"expected_revision": None, "graph": _chart(lead, dev)})
    _result("runtime.flow.apply", {"expected_revision": None, "graph": _chart(other, loner)})

    rows = _result("runtime.flow.list", {"instance_id": dev})["flow_charts"]
    assert [(row["graph_id"], row["owner_instance_id"]) for row in rows] == [(f"runtime_{lead}", lead)]
    assert set(rows[0]) == {"graph_id", "owner_instance_id", "updated_at", "revision"}
    assert rows[0]["revision"] == 1
    # The owner's own chart is one that holds it.
    assert [row["owner_instance_id"] for row in _result("runtime.flow.list", {"instance_id": other})["flow_charts"]] == [other]
    # Unscoped: the most recent charts, never more than five.
    assert {row["owner_instance_id"] for row in _result("runtime.flow.list")["flow_charts"]} == {lead, other}


def test_an_unscoped_chart_list_is_the_five_newest(qa_persona, dev_persona):
    """Mutation: answer every row when unscoped -> six, red."""
    _seed_workspace()
    for index in range(6):
        owner = _agent("qa", f"Owner {index}")
        _result("runtime.flow.apply", {"expected_revision": None, "graph": _chart(owner)})
    assert len(_result("runtime.flow.list")["flow_charts"]) == 5


def test_flow_reads_refuse_bad_params_and_sit_on_the_manifest():
    assert _call("runtime.flow.get")["error"]["data"]["reason"] == "invalid_parameters"
    assert _call("runtime.flow.list", {"instance_id": " "})["error"]["data"]["reason"] == "invalid_parameters"
    assert _call("runtime.flow.list", {"workspace_id": "x"})["error"]["data"]["reason"] == "invalid_parameters"
    manifest = serve_rpc.manifest()
    assert {"runtime.flow.get", "runtime.flow.list", "runtime.persona.instance.steering"} <= set(manifest["methods"])
    assert manifest["tiers"]["runtime.flow.get"] == manifest["tiers"]["runtime.flow.list"] == "console"
    assert manifest["tiers"]["runtime.persona.instance.steering"] == "read"


def test_steering_answers_each_agents_parents_as_the_frame_row_carries_them(qa_persona, dev_persona):
    """Mutation: answer ``parents`` in reverse order, or drop the ``flow_graph_id`` lookup -> red."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import read_persona_instance

    _seed_workspace()
    lead, second, dev, qa = (_agent("qa", "Lead"), _agent("qa", "Second"), _agent("dev", "Dev"),
                             _agent("dev", "QA"))
    _result("runtime.flow.apply", {"expected_revision": None, "graph": _chart(lead, dev, qa)})
    # A second parent set by a steer, not a chart: fan-in order keeps the chart's lead first.
    add_parent(PersonaInstanceStore(), dev, second)

    answer = _result("runtime.persona.instance.steering", {"workspace_id": WORKSPACE})
    assert answer["workspace_id"] == WORKSPACE
    by_id = {row["persona_instance_id"]: row for row in answer["steering"]}
    for agent_id, row in by_id.items():
        assert [parent["persona_instance_id"] for parent in row["parents"]] == \
            read_persona_instance(agent_id)["steered_by"]
    assert by_id[dev]["parents"] == [{"persona_instance_id": lead, "flow_graph_id": f"runtime_{lead}"},
                                     {"persona_instance_id": second, "flow_graph_id": None}]
    assert by_id[lead]["parents"] == [] and by_id[lead]["steers"] == [dev, qa]
    assert by_id[second]["steers"] == [dev]


def test_steering_answers_only_the_asked_workspace(qa_persona, dev_persona):
    """Mutation: drop the workspace filter in ``read_persona_instance_steering`` -> the stray agent rides, red."""
    _seed_workspace()
    _seed_workspace("ws_other_team")
    here = _agent("qa", "Here")
    there = _agent("qa", "There", workspace_id="ws_other_team")
    ids = {row["persona_instance_id"]
           for row in _result("runtime.persona.instance.steering", {"workspace_id": WORKSPACE})["steering"]}
    assert here in ids and there not in ids
    assert _call("runtime.persona.instance.steering")["error"]["data"]["reason"] == "invalid_params"
