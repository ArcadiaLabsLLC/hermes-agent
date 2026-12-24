"""The agents, templates, workspaces and realms: lean list calls with their detail calls.

Row RT-PKG-LIST-CALLS-RETURN-IDS-AND-A-SHORT-SUMMARY-SCOPED-TO-WHAT-A-SCREEN-SHOWS (owner 2026-12-03:
a list call returns ids with a short summary). Revision 12 keeps the full workspace inventory,
with explicit scope, completeness and the same action decisions on list and detail.
"""

from __future__ import annotations
from agent_runtime.chat_binding import add_instance


import pytest

from tests.agent_runtime.persona_samples import hold_model
from tests.agent_runtime.realm_reviews import reviewed
from agent_runtime.serve_methods import serve_rpc
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace, dev_persona, qa_persona


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": reviewed(method, params or {})})


def _result(method: str, params: dict | None = None) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


@pytest.fixture
def seeded(qa_persona, dev_persona):
    """Two personas (``qa`` with its own model), three workspaces (one archived), two realms (one
    archived), a placed agent, a busy instance and an instance whose profile is gone (stored, never offered)."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.agents import AgentStore

    qa_persona.hermes_profile = "qa"
    AgentStore().save(qa_persona)
    hold_model("qa", model="anthropic/claude-test", provider="openrouter")

    _seed_workspace()
    second = _result_of("runtime.workspace.create", {"name": "Second team", "idempotency_key": "ws-2"})
    realm = _result_of("runtime.realm.create", {"name": "Side realm"})
    _result_of("runtime.agent.create", {
        "persona_id": "qa", "workspace_id": WORKSPACE, "idempotency_key": "placed", "display_name": "Placed Agent"})
    _result_of("runtime.agent.create", {
        "persona_id": "dev", "idempotency_key": "unseated", "display_name": "Unseated Agent"})
    store = PersonaInstanceStore()
    busy = add_instance(store, persona_id="dev", placement_id="busy_agent_1", display_name="Busy Agent")
    orphan = add_instance(store, persona_id="dev", placement_id="listorphan_agent_7", display_name="Orphan Agent")
    orphan.role, orphan.persona_id = "profile", "profile_base_agent_gone"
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


def test_workspace_inventory_keeps_the_old_active_and_reads_each_match_once(monkeypatch):
    """Mutations: default to five, omit archived or loose rows, count only kept rows, reread activity,
    drop the task counts from WORKSPACE_LIST_FIELDS."""
    from collections import Counter
    from agent_runtime import work
    from agent_runtime.store import RealmStore, WorkspaceStore

    realm = RealmStore().create(name="Studio").id
    empty = RealmStore().create(name="Empty").id
    store = WorkspaceStore()
    ids = [_workspace_in(realm, f"Desk {day}", f"2026-03-{day:02}T00:00:00+00:00") for day in range(1, 8)]
    store.set_active(ids[0])
    store.archive(ids[2])
    loose = store.create(name="Unassigned").id
    activity, reads = work.read_activity, Counter()

    def counted(workspace_id):
        reads[workspace_id] += 1
        counts = {"tasks_running": 3, "needs_you": 0} if workspace_id == ids[1] else {}
        return {**activity(workspace_id), **counts}

    monkeypatch.setattr(work, "read_activity", counted)
    for scope, limit, matches, expected, complete in (
        (None, None, [*ids, loose], [*reversed(ids), loose], True),
        (None, 5, [*ids, loose], ids[::-1][:5], False),
        (realm, None, ids, ids[::-1], True),
        (realm, 2, ids, ids[::-1][:2], False),
        (realm, 7, ids, ids[::-1], True),
        (realm, 10, ids, ids[::-1], True),
        (empty, 1, [], [], True),
    ):
        reads.clear()
        params = {k: v for k, v in {"realm_id": scope, "limit": limit}.items() if v is not None}
        result = _result("runtime.workspace.list", params)
        assert result["scope"] == {"kind": "realm" if scope else "install", "realm_id": scope, "limit": limit}
        assert result["complete"] is complete
        assert result["active_workspace_id"] == ids[0]
        assert [row["id"] for row in result["workspaces"]] == expected
        assert reads == Counter(matches)
        if not params:
            rows = {row["id"]: row for row in result["workspaces"]}
            assert rows[ids[2]]["archived"] is True and rows[loose]["realm_id"] is None
            assert rows[ids[0]]["last_activity_at"] == "2026-03-01T00:00:00Z"
            assert set(rows[ids[0]]) == {
                "id", "name", "realm_id", "archived", "last_activity_at", "agents", "isolation", "repo_slots", "actions",
                "agent_names", "tasks_running", "needs_you",
            }
            # A reported zero stays zero; a workspace nobody counted yet says null, never zero.
            assert (rows[ids[1]]["tasks_running"], rows[ids[1]]["needs_you"]) == (3, 0)
            assert (rows[ids[0]]["tasks_running"], rows[ids[0]]["needs_you"]) == (None, None)


def test_workspace_inventory_counts_only_exact_placements_and_agrees_with_detail(seeded):
    """Mutation: count all offered instances, including global or unrelated ones."""
    rows = _result("runtime.workspace.list")["workspaces"]
    row = next(item for item in rows if item["id"] == WORKSPACE)
    detail = _result("runtime.workspace.get", {"workspace_id": WORKSPACE})["workspace"]
    assert row["agents"] == len(detail["agent_ids"]) == 1 and row.pop("agent_names") == ["Placed Agent"]
    assert row == {key: detail[key] for key in row}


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
    assert reply["error"]["data"]["reason"] == ("invalid_request" if method == "runtime.realm.get" else "invalid_params")


def test_a_list_row_says_when_its_picture_changed(seeded):
    from hermes_cli.profiles import get_profile_dir

    def rows():
        personas = _result("runtime.persona.list")
        placed = _result("runtime.persona.instance.list")["persona_instances"]
        return [*(row for key in ("agents", "available_personas") for row in personas[key] if row["persona_id"] == "qa"),
                next(row for row in placed if row["display_name"] == "Placed Agent"),  # it has a profile of its own
                next(row for row in placed if row["display_name"] == "Busy Agent")]  # and this one none

    homes = [get_profile_dir(name) for name in ("qa", rows()[2]["profile_id"])]
    pictures = [home / "assets" / "avatar.png" for home in homes]

    def versions():
        agent, template, placed, bare = (row["avatar_version"] for row in rows())
        assert agent == template and bare is None
        return agent, placed

    assert versions() == (None, None)
    seen = []
    for drawn in (b"one", b"two", b"three"):  # the first two are of one size
        for picture in pictures:
            picture.parent.mkdir(exist_ok=True)
            picture.write_bytes(drawn)
        seen.append(versions())
        assert versions() == seen[-1]
    for one in zip(*seen):
        assert None not in one and len(set(one)) == 3
    for picture in pictures:
        picture.unlink()
    assert versions() == (None, None)
