"""The Launcher fixture must reflect real producers, including nullable states."""
import json
from pathlib import Path

import pytest

from agent_runtime.discussions import DefinitionError
from tests.agent_runtime.discussion_principal import call as execute
from agent_runtime.discussions import DiscussionError
from tests.agent_runtime.test_discussion_definition_store import access, write_definition
from tests.agent_runtime.discussion_wire_cases import wire_cases
from tests.agent_runtime.test_discussion_runtime import engine, begin
from tests.agent_runtime.test_discussion_definitions import table_value

pytestmark = pytest.mark.timeout(90)


def test_producer_fixture(tmp_path):
    cases = wire_cases(tmp_path)
    live, ended = cases["live"], cases["ended"]
    assert len({m["instance_id"] for m in live["members"]}) == 2
    assert len({m["session_id"] for m in live["members"]}) == 2
    assert len({m["profile"] for m in live["members"]}) == 1
    assert ended["run"]["phase"] == "ended"
    assert ended["log"]["events"][:len(live["log"]["events"])] == live["log"]["events"]
    fixture = Path(__file__).parents[1] / "fixtures" / "discussion_wire_v1.json"
    expected = json.loads(Path(fixture).read_text(encoding="utf-8"))
    for key in ("capabilities", "preset", "table", "tables", "roster"):
        assert cases[key] == expected[key], key
    for key in ("live", "ended", "room"):
        assert cases[key].keys() == expected[key].keys()
        assert cases[key]["run"].keys() == expected[key]["run"].keys()
        assert cases[key]["members"][0].keys() == expected[key]["members"][0].keys()
        assert cases[key]["tasks"][0].keys() == expected[key]["tasks"][0].keys()
        assert [
            event["completion_detail"] for event in cases[key]["log"]["events"] if event["kind"] == "room.activity"
        ] == [
            event["completion_detail"] for event in expected[key]["log"]["events"] if event["kind"] == "room.activity"
        ]
    # MUTATION: read only ``$.discussion.name`` and a table's row has no name.
    assert [row["name"] for row in cases["runs"]["runs"]] == [live["run"]["initial"]["table"]["spec"]["name"]]
    assert cases["runs"]["runs"][0].keys() == expected["runs"]["runs"][0].keys()
    assert cases["room"]["run"]["table_id"] is None
    assert cases["room"]["run"]["initial"] == expected["room"]["run"]["initial"]


def test_custom_keeps_configuration_and_obeys_revision_and_live_fences(engine):
    service, _ = engine
    begin(service)
    record = service.definitions.get(access('ws'), 'table', 'ws', 'table')
    with pytest.raises(DefinitionError, match="table_busy"):
        execute(service, "table.custom", {"client_scope": "a"*64, "idempotency_key": "custom", "workspace_id": "ws", "table_id": "table",
                                         "expect_revision": record.revision}, actor_id="operator")
    spec = record.spec.to_dict()
    write_definition(service.definitions, 'table', 'save', 'ws', 'custom', expect_revision=0, spec=spec)
    write_definition(service.definitions, 'preset', 'save', 'ws', 'recipe', expect_revision=0, spec={'name': 'Recipe', 'preferred_capacity': 'auto', 'configuration': spec['configuration']})
    loaded = write_definition(service.definitions, 'table', 'load_preset', 'ws', 'custom', expect_preset_revision=1, preset_id='recipe', expect_revision=1)
    result = execute(service, "table.custom", {"client_scope": "a"*64, "idempotency_key": "custom", "workspace_id": "ws", "table_id": "custom",
                     "expect_revision": loaded.revision}, actor_id="operator")["record"]
    assert result["spec"] == loaded.spec.to_dict()
    assert result["preset_origin"] is None
    assert result["revision"] == loaded.revision + 1
    with pytest.raises(DefinitionError, match="stale_revision"):
        write_definition(service.definitions, 'table', 'custom', 'ws', 'custom', expect_revision=loaded.revision)


def test_definition_dispatch_preserves_reads_revisions_and_drain(engine):
    service, _ = engine
    def call(operation, **params):
        if "expect_revision" in params:
            params["idempotency_key"] = operation + str(params["expect_revision"])
        return execute(service, operation, {"workspace_id": "ws", "client_scope": "a"*64, **params}, actor_id="operator")
    table = table_value()
    for family, spec in (("table", table), ("preset", {"name": "Recipe", "preferred_capacity": "auto",
                                                       "configuration": table["configuration"]})):
        identity = {family + "_id": "draft"}
        saved = call(family + ".save", **identity, expect_revision=0, spec=spec)["record"]
        if family == "table":
            assert call("table.get", **identity)["record"] == saved
        assert call(family + ".list")["records"] == [saved]
        with pytest.raises(DefinitionError, match="stale_revision"):
            call(family + ".delete", **identity, expect_revision=2)
        assert call(family + ".delete", **identity, expect_revision=1)["deleted"]["revision"] == 2
        assert call(family + ".list")["records"] == []
    service.close()
    assert call("table.list")["records"] == []
    with pytest.raises(DiscussionError, match="runtime stopping"):
        call("table.save", table_id="other", expect_revision=0, spec=table)
    with pytest.raises(DiscussionError, match="workspace not found"):
        execute(service, "roster", {"workspace_id": "foreign", "purpose": "room", "client_scope": "a"*64}, actor_id="operator")
