"""The agents, templates, workspaces and realms: lean list calls with their detail calls.

Row RT-PKG-LIST-CALLS-RETURN-IDS-AND-A-SHORT-SUMMARY-SCOPED-TO-WHAT-A-SCREEN-SHOWS (owner 2026-12-03:
a list call returns ids with a short summary, scoped to what a screen shows; with no scope, the 5 most
recent). One fixture builds both the frame and the calls: each lean row's fields are the frame's values
for that id, and each detail call answers the frame's row. The handlers' module and the domain reads
never reach into ``agent_runtime.snapshot`` (plan ``hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.vocabulary import to_jsonable
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace, dev_persona, qa_persona

ROOT = Path(__file__).resolve().parents[2]


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


def _result(method: str, params: dict | None = None) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


#: Lean-row fields that are live reads the frame does not hold (``working``: Hermes' busy verdict,
#: read at call time; ``test_persona_instance_working_push`` pins it).
LIVE_FIELDS = {"working"}


#: A lean key the frame row names otherwise: the loaded chat is the frame's ``default_chat_session_id``.
_FRAME_KEY = {"loaded_chat_session_id": "default_chat_session_id"}


def _lean_of(frame_row: dict, lean: dict) -> dict:
    return {key: lean[key] if key in LIVE_FIELDS else frame_row.get(_FRAME_KEY.get(key, key)) for key in lean}


@pytest.fixture
def seeded(qa_persona, dev_persona):
    """Two personas (``qa`` with its own model), three workspaces (one archived), two realms (one
    archived), a placed agent, a busy instance and an instance whose profile is gone (stored, never offered)."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import WorkerSessionState
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.agents import AgentStore

    qa_persona.model, qa_persona.provider = "anthropic/claude-test", "openrouter"
    AgentStore().save(qa_persona)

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
    archived_workspace = WorkspaceStore().create(name="Old team")
    WorkspaceStore().archive(archived_workspace.id)
    archived_realm = _result_of("runtime.realm.create", {"name": "Old realm"})
    RealmStore().archive(archived_realm["id"])
    return {"workspace": second, "realm": realm, "orphan": orphan.id, "busy": busy.id,
            "archived_workspace": archived_workspace.id, "archived_realm": archived_realm["id"]}


def _result_of(method: str, params: dict) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


def _frame() -> dict:
    from agent_runtime.snapshot import build_snapshot

    return to_jsonable(build_snapshot())


INSTANCE_LIST_FIELDS = {"persona_instance_id", "persona_id", "role", "profile_id", "loaded_chat_session_id",
                        "display_name", "state", "effective_model",
                        "character_assignment", "workspace_id", "updated_at", "address", "working"}


def test_one_workspaces_instance_list_is_its_own_agents(seeded):
    """KILLING MUTATION (lane w1127m-hmreshape, seen red): ``read_persona_instance_list`` dropping the
    workspace filter -- the unseated and busy agents join the workspace's list."""

    frame = _frame()
    rows = _result("runtime.persona.instance.list", {"workspace_id": WORKSPACE})["persona_instances"]

    assert [row["display_name"] for row in rows] == ["Placed Agent"]
    assert set(rows[0]) == INSTANCE_LIST_FIELDS
    assert rows[0] == _lean_of(frame["persona_instances"][rows[0]["persona_instance_id"]], rows[0])
    assert _result("runtime.persona.instance.list", {"workspace_id": "ws_nobody"})["persona_instances"] == []


def test_an_instance_list_row_is_the_frames_row_for_that_id(seeded):
    """KILLING MUTATION (seen red): ``persona_instance_list_row`` reading ``instance.model`` for
    ``effective_model`` -- the placed agent inherits ``qa``'s model, so its row names none."""

    frame = _frame()
    rows = _result("runtime.persona.instance.list")["persona_instances"]

    placed = next(row for row in rows if row["display_name"] == "Placed Agent")
    assert placed["effective_model"] == "anthropic/claude-test"
    assert seeded["orphan"] not in {row["persona_instance_id"] for row in rows}
    for row in rows:
        assert set(row) == INSTANCE_LIST_FIELDS
        assert row == _lean_of(frame["persona_instances"][row["persona_instance_id"]], row)


def test_an_unscoped_instance_list_is_the_five_newest(seeded):
    """KILLING MUTATION (seen red): ``read_persona_instance_list`` keeping every instance when unscoped."""

    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    for n in range(4):
        store.add_instance(persona_id="dev", placement_id=f"extra_agent_{n}", display_name=f"Extra {n}")
    frame = _frame()
    rows = _result("runtime.persona.instance.list")["persona_instances"]

    newest = sorted(frame["persona_instances"].values(), key=lambda r: (r["updated_at"] or "", r["persona_instance_id"]),
                    reverse=True)[:5]
    assert len(frame["persona_instances"]) > 5
    assert [row["persona_instance_id"] for row in rows] == [row["persona_instance_id"] for row in newest]


def test_an_instances_detail_carries_the_frames_row(seeded):
    """KILLING MUTATION (seen red): ``persona_instance_detail_for_id`` without ``persona_instance``."""

    frame = _frame()
    busy = _result("runtime.persona.instance.detail", {"instance_id": seeded["busy"]})
    orphan = _result("runtime.persona.instance.detail", {"instance_id": seeded["orphan"]})

    assert busy["persona_instance"] == frame["persona_instances"][seeded["busy"]]
    assert busy["persona_instance"]["state"] == "running"
    assert orphan["persona_instance"] is None
    assert _result("runtime.persona.instance.detail", {"instance_id": "personainst_nope"})["found"] is False


def _named_once(seeded):
    """Two re-keyed ``dev`` agents: Neko stored under its canonical id AND an alias (the alias sorts first),
    and Solo stored under an alias alone."""

    from tests.agent_runtime.test_persona_instance_identity import _seed_row

    _seed_row("personainst_neko_supervisor", persona_id="dev", display_name="Neko Supervisor")
    _seed_row("persona_personainst_neko_supervisor", persona_id="dev", display_name="Neko Lead")
    _seed_row("persona_personainst_solo", persona_id="dev", display_name="Solo Agent")
    return {"neko": "personainst_neko_supervisor", "neko_alias": "persona_personainst_neko_supervisor",
            "solo": "personainst_solo", "solo_alias": "persona_personainst_solo"}


def _instance_of_address(row: dict) -> str:
    from agent_runtime.vocabulary import address

    return address.parse(row["address"]).get(address.Kind.PERSONA_INSTANCE)


def test_a_rekeyed_agent_is_named_by_its_canonical_id_in_every_call(seeded):
    """RT-FU-EVERY-AGENT-CALL-NAMES-AN-AGENT-BY-THE-SAME-ID: an agent hermes re-keyed is one agent, named by
    its canonical id, in the profile list's placements, the instance list and the detail, and its address is
    built from that id; the detail takes the alias too and answers by the canonical id.

    KILLING MUTATIONS (lane w1127m-hmid, each seen red): ``read_persona_instance_list`` listing each stored
    record by its own id (the aliased agents list by their aliases, Neko twice); ``_by_identity`` keeping the
    first record seen (the alias record, sorted first, answers for Neko: "Neko Lead"); the detail matching the
    stored ``instance.id == token`` (asked by its alias, Neko answers by the alias); ``persona_instance_summary`` building
    the address from ``instance.id`` (Solo's detail address names its alias)."""

    ids = _named_once(seeded)
    listed = _result("runtime.persona.instance.list")["persona_instances"]
    personas = _result("runtime.persona.list")
    placed = [p["persona_instance_id"] for row in personas["agents"] + personas["available_personas"]
              for p in row["placements"]] + [row["persona_instance_id"] for row in personas["unlisted_instances"]]

    listed_ids = [row["persona_instance_id"] for row in listed]
    assert sorted(listed_ids) == sorted(set(listed_ids))
    assert {ids["neko"], ids["solo"]} <= set(listed_ids) <= set(placed)
    assert not {ids["neko_alias"], ids["solo_alias"]} & (set(listed_ids) | set(placed))
    by_id = {row["persona_instance_id"]: row for row in listed}
    assert by_id[ids["neko"]]["display_name"] == "Neko Supervisor", "the record stored under the canonical id answers"
    for row in listed:
        assert _instance_of_address(row) == row["persona_instance_id"]

    for asked, canonical, name in ((ids["neko"], ids["neko"], "Neko Supervisor"),
                                   (ids["neko_alias"], ids["neko"], "Neko Supervisor"),
                                   (ids["solo"], ids["solo"], "Solo Agent"),
                                   (ids["solo_alias"], ids["solo"], "Solo Agent")):
        detail = _result("runtime.persona.instance.detail", {"instance_id": asked})
        row = detail["persona_instance"]
        assert detail["persona_instance_id"] == canonical, asked
        assert (row["persona_instance_id"], row["agent_profile_id"], row["display_name"]) == (canonical, canonical, name)
        assert _instance_of_address(row) == canonical, asked
        assert row["visibility_ref"]["id"] == canonical, asked
    assert _result("runtime.persona.instance.detail", {"instance_id": "personainst_nobody"})["found"] is False


def test_a_verb_given_a_rekeyed_agents_canonical_id_reaches_its_record(seeded):
    """A verb that takes an instance id reaches an agent stored only under an alias by the canonical id
    every list names it by, and by the alias, and writes the record it found (no second record).

    KILLING MUTATION (lane w1127m-hmid, seen red): ``_resolve_stored_instance_id`` returning ``None`` after
    the alias candidates (the canonical id is not found)."""

    from agent_runtime.agents import PersonaInstanceStore

    ids = _named_once(seeded)
    for asked, name in ((ids["solo"], "Solo Renamed"), (ids["solo_alias"], "Solo Again")):
        _result("runtime.persona.instance.update_profile", {"persona_instance_id": asked, "display_name": name})
        assert PersonaInstanceStore().get(ids["solo_alias"]).display_name == name, asked
        assert _result("runtime.persona.instance.detail", {"instance_id": ids["solo"]})[
            "persona_instance"]["display_name"] == name
    assert [i.id for i in PersonaInstanceStore().list_all() if "solo" in i.id] == [ids["solo_alias"]]
    assert _call("runtime.persona.instance.update_profile",
                 {"persona_instance_id": "personainst_nobody", "display_name": "x"}).get("error")


PERSONA_LIST_FIELDS = {"persona_id", "display_name", "profile_readiness", "home_agent"}


def test_a_persona_list_row_is_the_frames_row_for_that_id(seeded):
    """KILLING MUTATION (seen red): ``read_persona_list`` answering ``not_checked`` for every row --
    Home's agent loses its walked readiness."""

    frame = _frame()
    personas = _result("runtime.persona.list")
    frame_agents = {row["persona_id"]: row for row in frame["agents"] if not row.get("runtime_agent_kind")}
    frame_templates = {row["persona_id"]: row for row in frame["available_personas"]}

    assert [row["persona_id"] for row in personas["agents"]] == list(frame_agents)
    assert {"qa", "dev"} <= set(frame_agents)
    assert {row["profile_readiness"] for row in personas["agents"]} - {"not_checked"}, "Home's agent is walked"
    for row in personas["agents"]:
        assert set(row) == PERSONA_LIST_FIELDS | {"placements"}
        row = {key: value for key, value in row.items() if key != "placements"}
        assert row == _lean_of(frame_agents[row["persona_id"]], row)
    assert [row["persona_id"] for row in personas["available_personas"]] == list(frame_templates)
    for row in personas["available_personas"]:
        assert set(row) == PERSONA_LIST_FIELDS - {"home_agent"} | {"placements"}
        row = {key: value for key, value in row.items() if key != "placements"}
        assert row == _lean_of(frame_templates[row["persona_id"]], row)


def test_a_persona_list_says_where_each_profile_is_placed(seeded):
    """RT-PKG-ETERNIA-READS-WHERE-EACH-AGENT-PROFILE-IS-PLACED-WITH-ONE-CALL: Eternia's Team panel reads
    each profile's placements, by canonical id, and the instances no listed profile names, off this call;
    every one is the frame's instance and identity map (the frame Eternia stops reading).

    KILLING MUTATIONS (seen red): ``profile_placements`` naming each instance by its stored id (the
    aliased record is named twice, once by its alias); keeping an unlisted instance out of ``unlisted``;
    reading every instance's workspace as ``None``; reading the stored instances without the roster's
    offer (the orphan is named)."""

    from tests.agent_runtime.test_persona_instance_identity import _seed_row

    _seed_row("personainst_neko_supervisor", persona_id="neko_supervisor", display_name="Neko Supervisor")
    _seed_row("persona_personainst_neko_supervisor", persona_id="neko_supervisor", display_name="Neko Lead")
    frame = _frame()
    personas = _result("runtime.persona.list")
    canonical = frame["identity_map"]
    expected: dict[str, set] = {}
    for instance_id, row in frame["persona_instances"].items():
        expected.setdefault(row["persona_id"], set()).add(
            (canonical.get(instance_id, instance_id), row.get("workspace_id")))

    named = {row["persona_id"]: row["placements"] for row in personas["agents"] + personas["available_personas"]}
    placed = {persona_id: {(p["persona_instance_id"], p["workspace_id"]) for p in rows}
              for persona_id, rows in named.items() if rows}
    unlisted = personas["unlisted_instances"]
    assert placed == {persona_id: pairs for persona_id, pairs in expected.items() if persona_id in named}
    [placed_here] = [row for row in frame["persona_instances"].values() if row.get("workspace_id") == WORKSPACE]
    assert named[placed_here["persona_id"]] == [
        {"persona_instance_id": placed_here["persona_instance_id"], "workspace_id": WORKSPACE}]
    assert None in {placement[1] for placement in placed["dev"]}
    assert unlisted == [{"persona_instance_id": "personainst_neko_supervisor", "persona_id": "neko_supervisor",
                         "workspace_id": None}]
    every = [p["persona_instance_id"] for rows in named.values() for p in rows] + [u["persona_instance_id"] for u in unlisted]
    assert len(every) == len(set(every)) and seeded["orphan"] not in every


def test_a_personas_detail_is_the_frames_row(seeded):
    """KILLING MUTATION (seen red): ``read_persona_template`` calling ``persona_readiness`` over the one
    asked agent alone -- Home is then decided over that one, so a non-Home agent reads ``home_agent``."""

    frame = _frame()
    frame_agents = {row["persona_id"]: row for row in frame["agents"] if not row.get("runtime_agent_kind")}
    for persona_id, frame_row in frame_agents.items():
        detail = _result("runtime.persona.get", {"persona_id": persona_id})["persona"]
        assert detail == frame_row
        assert "missing_skills" in detail and "missing_mcp_servers" in detail
    for template in frame["available_personas"]:
        assert _result("runtime.persona.get", {"persona_id": template["persona_id"]})["persona"] == template


WORKSPACE_LIST_FIELDS = {"id", "name", "realm_id", "archived", "last_activity_at", "agents", "isolation", "repo_slots"}
REALM_LIST_FIELDS = {"id", "name", "archived", "default_workspace_id", "slug", "server_id", "workspaces", "sync"}
#: What the scope band reads off each list row (RT-FU-THE-REALM-AND-WORKSPACE-LISTS-CARRY-WHAT-THE-SCOPE-BAND-SHOWS).
WORKSPACE_BAND_FIELDS = ("agents", "isolation", "repo_slots")
REALM_BAND_FIELDS = ("slug", "server_id", "workspaces", "sync")


def test_a_workspace_and_realm_list_row_is_the_frames_row_for_that_id(seeded):
    """KILLING MUTATIONS (seen red): ``read_workspace_list`` listing without the archived workspaces; a list
    reading no persona instances (the agent count 0); a field left out of ``WORKSPACE_LIST_FIELDS`` /
    ``REALM_LIST_FIELDS``. Each band field equals the detail read's for the same id."""

    from agent_runtime.store import RealmStore

    side = RealmStore().get(seeded["realm"]["id"])
    side.default_workspace_id = seeded["workspace"]["id"]
    RealmStore().save(side)
    frame = _frame()
    frame_workspaces = {row["id"]: row for row in frame["workspaces"]}
    frame_realms = {row["id"]: row for row in frame["realms"]}
    realms = _result("runtime.realm.list")
    workspaces = _result("runtime.workspace.list")["workspaces"]

    assert sorted(row["id"] for row in realms["realms"]) == sorted(frame_realms)
    assert [row["id"] for row in realms["realms"]] == [
        row["id"] for row in sorted(frame["realms"], key=lambda row: (row["updated_at"], row["id"]), reverse=True)]
    assert {WORKSPACE, seeded["workspace"]["id"], seeded["archived_workspace"]} <= {row["id"] for row in workspaces}
    assert {seeded["realm"]["id"], seeded["archived_realm"]} <= {row["id"] for row in realms["realms"]}
    for row in workspaces:
        assert set(row) == WORKSPACE_LIST_FIELDS
        assert row == _lean_of(frame_workspaces[row["id"]], row)
    for row in realms["realms"]:
        assert set(row) == REALM_LIST_FIELDS
        assert row == _lean_of(frame_realms[row["id"]], row)
    for row in workspaces:
        detail = _result("runtime.workspace.get", {"workspace_id": row["id"]})["workspace"]
        assert {key: row[key] for key in WORKSPACE_BAND_FIELDS} == {key: detail[key] for key in WORKSPACE_BAND_FIELDS}
    for row in realms["realms"]:
        detail = _result("runtime.realm.get", {"realm_id": row["id"]})["realm"]
        assert {key: row[key] for key in REALM_BAND_FIELDS} == {key: detail[key] for key in REALM_BAND_FIELDS}
    assert any(row["agents"] for row in workspaces)
    assert {row["id"]: row["default_workspace_id"] for row in realms["realms"]}[side.id] == seeded["workspace"]["id"]
    assert frame_workspaces[seeded["archived_workspace"]]["archived"] is True
    assert frame_realms[seeded["archived_realm"]]["archived"] is True
    assert _result("runtime.workspace.list")["active_workspace_id"] == frame["active_workspace_id"]
    assert (realms["active_realm_id"], realms["default_realm_id"]) == (frame["active_realm_id"], frame["default_realm_id"])


def _workspace_in(realm_id: str, name: str, used: str | None) -> str:
    from datetime import datetime

    from agent_runtime.work import record_chat_turn

    workspace_id = _result_of("runtime.workspace.create",
                              {"name": name, "idempotency_key": f"ws-{name}", "realm_id": realm_id})["id"]
    if used is not None:
        record_chat_turn([workspace_id], when=datetime.fromisoformat(used))
    return workspace_id


def test_the_workspace_list_is_scoped_by_realm_newest_first(seeded):
    """A realm's workspaces, most recently used first (never used last); unscoped, every workspace, newest first.

    KILLING MUTATION (seen red): ``read_workspace_list`` dropping the realm filter (the other realms'
    workspaces join)."""

    realm = seeded["realm"]["id"]
    never = _workspace_in(realm, "Never used", None)
    old = _workspace_in(realm, "Used long ago", "2026-01-02T00:00:00+00:00")
    new = _workspace_in(realm, "Used lately", "2026-06-02T00:00:00+00:00")

    scoped = _result("runtime.workspace.list", {"realm_id": realm})["workspaces"]
    assert [row["id"] for row in scoped] == [new, old, never]
    assert [row["last_activity_at"] for row in scoped] == ["2026-06-02T00:00:00Z", "2026-01-02T00:00:00Z", None]
    assert [row["id"] for row in _result("runtime.workspace.list", {"realm_id": realm, "limit": 1})["workspaces"]] == [new]

    unscoped = _result("runtime.workspace.list")["workspaces"]
    assert {new, old, never, WORKSPACE, seeded["workspace"]["id"]} <= {row["id"] for row in unscoped}
    assert unscoped[0]["id"] == new
    assert [row["last_activity_at"] or "" for row in unscoped] == sorted(
        (row["last_activity_at"] or "" for row in unscoped), reverse=True)


def test_a_realms_instance_list_is_its_workspaces_agents(seeded):
    """``runtime.persona.instance.list(realm_id)`` answers the agents placed in that realm's workspaces only.

    KILLING MUTATION (seen red): ``read_persona_instance_list`` keeping every placed agent for a realm."""

    realm = seeded["realm"]["id"]
    workspace_id = _workspace_in(realm, "Realm team", None)
    placed = _result_of("runtime.agent.create", {
        "persona_id": "dev", "workspace_id": workspace_id, "idempotency_key": "realm-placed",
        "display_name": "Realm Agent"})

    rows = _result("runtime.persona.instance.list", {"realm_id": realm})["persona_instances"]
    assert [row["display_name"] for row in rows] == ["Realm Agent"]
    assert rows[0]["workspace_id"] == workspace_id
    assert rows[0]["persona_instance_id"] == placed["persona_instance_id"]


@pytest.mark.parametrize("method", ["runtime.persona.instance.list", "runtime.workspace.list"])
def test_an_unknown_realm_scope_is_not_found(method):
    """KILLING MUTATION (seen red): the agent list skipping its realm check (an empty list answers)."""

    reply = _call(method, {"realm_id": "realm_nope"})
    assert reply["error"]["code"] == 4001
    assert reply["error"]["data"] == {"reason": "not_found", "realm_id": "realm_nope"}


def test_a_workspace_and_realm_detail_is_the_frames_row(seeded):
    """KILLING MUTATION (seen red): ``read_workspace`` scoping no instances (``persona_instances=()``)
    -- the placed agent leaves its workspace's row."""

    frame = _frame()
    for row in frame["workspaces"]:
        assert _result("runtime.workspace.get", {"workspace_id": row["id"]})["workspace"] == row
    for row in frame["realms"]:
        assert _result("runtime.realm.get", {"realm_id": row["id"]})["realm"] == row
    placed = _result("runtime.workspace.get", {"workspace_id": WORKSPACE})["workspace"]
    assert placed["live_scoped_agent_count"] == 1


@pytest.mark.parametrize(
    "method,params",
    [("runtime.persona.get", {"persona_id": "nope"}), ("runtime.workspace.get", {"workspace_id": "ws_nope"}),
     ("runtime.realm.get", {"realm_id": "realm_nope"})],
)
def test_an_unknown_detail_id_is_not_found(method, params):
    reply = _call(method, params)
    assert reply["error"]["code"] == 4001
    assert reply["error"]["data"]["reason"] == "not_found"


@pytest.mark.parametrize(
    "method,params",
    [
        ("runtime.persona.instance.list", {"workspace_id": 7}),
        ("runtime.persona.instance.list", {"workspace_id": " "}),
        ("runtime.persona.instance.list", {"realm_id": 7}),
        ("runtime.persona.instance.list", {"realm_id": "r", "workspace_id": "w"}),
        ("runtime.workspace.list", {"limit": 0}),
        ("runtime.workspace.list", {"limit": True}),
        ("runtime.realm.list", {"limit": "3"}),
        ("runtime.persona.list", {"workspace_id": "w"}),
        ("runtime.workspace.list", {"workspace_id": "w"}),
        ("runtime.realm.list", {"realm_id": "r"}),
        ("runtime.persona.get", {}),
        ("runtime.workspace.get", {"workspace_id": ["w"]}),
        ("runtime.realm.get", {"realm_id": "r", "extra": 1}),
    ],
)
def test_a_list_or_detail_call_refuses_a_bad_param(method, params):
    reply = _call(method, params)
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
        "agent_runtime/serve/rpc/serve_rpc/reads.py",
        "agent_runtime/agents/identity/persona_assignments/roster.py",
        "agent_runtime/agents/identity/persona_assignments/summary.py",
        "agent_runtime/agents/identity/persona_assignments/detail.py",
        "agent_runtime/agents/identity/persona_templates/listing.py",
        "agent_runtime/agents/identity/persona_templates/rows.py",
        "agent_runtime/workspaces/manage/workspace_lists.py",
        "agent_runtime/workspaces/manage/workspace_rows.py",
    ],
)
def test_the_list_reads_import_nothing_under_the_snapshot(relative):
    """The handlers and the domain reads they call stay below the read model (plan §4)."""

    imported = _imported_modules(ROOT / relative)
    assert imported, relative
    assert not {name for name in imported if name == "agent_runtime.snapshot" or name.startswith("agent_runtime.snapshot.")}
