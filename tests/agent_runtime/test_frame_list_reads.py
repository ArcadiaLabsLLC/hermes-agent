"""The frame's lists, each its own call: every list RPC answers the rows the snapshot frame carries.

Rows RT-PKG-ETERNIA-LISTS-THE-AGENTS-WITH-ONE-CALL, RT-PKG-ETERNIA-LISTS-WORKSPACES-AND-REALMS-WITH-ONE-CALL
and RT-PKG-ETERNIA-READS-AGENT-TEMPLATES-WITH-READINESS-IN-ONE-CALL (owner 2026-12-03: "make sure we are
doing rpc too not reading from the big frame"). One fixture builds both the frame and the calls, so Eternia
swaps its read source with no shape change; and the handlers' module never reaches into
``agent_runtime.snapshot`` (plan ``hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from agent_runtime import serve_rpc
from agent_runtime.serde import to_jsonable
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace, dev_persona, qa_persona  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


def _result(method: str) -> dict:
    reply = _call(method)
    assert "error" not in reply, reply
    return reply["result"]


@pytest.fixture
def seeded(qa_persona, dev_persona):  # noqa: F811
    """Two personas, two workspaces, a second realm, a placed agent, a busy instance and an
    instance whose profile is gone (stored, never offered)."""

    from agent_runtime.persona_assignments import PersonaInstanceStore
    from agent_runtime.states import WorkerSessionState

    _seed_workspace()
    second = _result_of("runtime.workspace.create", {"name": "Second team", "idempotency_key": "ws-2"})
    realm = _result_of("runtime.realm.create", {"name": "Side realm"})
    _result_of("runtime.agent.create", {
        "persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "placed", "display_name": "Placed Agent"})
    _result_of("runtime.agent.create", {
        "persona_id": "dev", "idempotency_key": "unseated", "display_name": "Unseated Agent"})
    store = PersonaInstanceStore()
    busy = store.add_instance(persona_id="dev", placement_id="busy_agent_1", display_name="Busy Agent")
    busy.state = WorkerSessionState.RUNNING
    store.update(busy)
    orphan = store.add_instance(persona_id="dev", placement_id="listorphan_agent_7", display_name="Orphan Agent")
    orphan.role, orphan.profile_id = "profile", "base_agent_gone"
    store.update(orphan)
    return {"workspace": second, "realm": realm, "orphan": orphan.id}


def _result_of(method: str, params: dict) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


def _frame() -> dict:
    from agent_runtime.snapshot import build_snapshot

    return to_jsonable(build_snapshot())


def test_the_instance_list_answers_the_frames_roster_rows(seeded):
    """KILLING MUTATIONS (lane w1127m-hmreads, each seen red): ``offered_persona_instances`` without
    ``offered`` (the orphan is listed); the frame's ``persona_rows`` phase building its rows with no
    personas (``persona_instance_rows(self.persona_instances, {})``)."""

    frame = _frame()
    rows = _result("runtime.persona.instance.list")["persona_instances"]

    assert {"Placed Agent", "Busy Agent"} <= {row["display_name"] for row in rows}
    assert seeded["orphan"] not in {row["persona_instance_id"] for row in rows}
    assert rows == list(frame["persona_instances"].values())


def test_the_workspace_and_realm_lists_answer_the_frames_rows_and_ids(seeded):
    """KILLING MUTATION (seen red): ``read_workspace_list`` scoping no instances
    (``persona_instances=()``) -- the placed agent leaves its workspace row."""

    frame = _frame()
    workspaces = _result("runtime.workspace.list")
    realms = _result("runtime.realm.list")

    assert {row["id"] for row in workspaces["workspaces"]} >= {WORKSPACE, seeded["workspace"]["id"]}
    assert seeded["realm"]["id"] in {row["id"] for row in realms["realms"]}
    assert workspaces == {key: frame[key] for key in ("workspaces", "active_workspace_id")}
    assert realms == {key: frame[key] for key in ("realms", "active_realm_id", "default_realm_id")}


def test_the_persona_list_answers_the_frames_agents_and_templates(seeded):
    """KILLING MUTATIONS (seen red): ``persona_template_rows`` passing ``readiness=None`` (every row
    walked, the demand rule lost); ``read_persona_list`` dropping the busy instances' agent rows."""

    frame = _frame()
    personas = _result("runtime.persona.list")

    persona_rows = [row for row in personas["agents"] if row.get("runtime_agent_kind") != "persona_instance"]
    assert {row["persona_id"] for row in persona_rows} >= {"qa", "dev"}
    assert {row["profile_readiness"] for row in persona_rows if row["persona_id"] in ("qa", "dev")} == {"not_checked"}
    assert "Busy Agent" in {row["display_name"] for row in personas["agents"] if row.get("runtime_agent_kind")}
    assert all("profile_readiness" in row and "missing_skills" in row for row in persona_rows)
    assert personas == {key: frame[key] for key in ("agents", "available_personas")}


@pytest.mark.parametrize(
    "method", ["runtime.persona.instance.list", "runtime.persona.list", "runtime.workspace.list", "runtime.realm.list"]
)
def test_a_list_read_takes_no_params(method):
    reply = _call(method, {"workspace_id": "foreign"})
    assert reply["error"]["code"] == -32602
    assert reply["error"]["data"]["reason"] == "invalid_params"


def _imported_modules(path: Path) -> set[str]:
    """Every module a file imports, function bodies included, relative imports resolved."""

    package = ".".join(path.relative_to(ROOT).with_suffix("").parts[:-1])
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package.rsplit(".", node.level - 1)[0] if node.level else ""
            module = ".".join(part for part in (base, node.module or "") if part)
            found.add(module)
            found.update(f"{module}.{alias.name}" for alias in node.names)
    return found


@pytest.mark.parametrize(
    "relative",
    [
        "agent_runtime/serve_rpc/reads.py",
        "agent_runtime/persona_assignments/roster.py",
        "agent_runtime/persona_templates/listing.py",
        "agent_runtime/persona_templates/rows.py",
        "agent_runtime/store/listing.py",
        "agent_runtime/store/rows.py",
    ],
)
def test_the_list_reads_import_nothing_under_the_snapshot(relative):
    """The handlers and the domain reads they call stay below the read model (plan §4)."""

    imported = _imported_modules(ROOT / relative)
    assert imported, relative
    assert not {name for name in imported if name == "agent_runtime.snapshot" or name.startswith("agent_runtime.snapshot.")}
