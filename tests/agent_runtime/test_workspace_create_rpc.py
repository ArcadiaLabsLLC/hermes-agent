from concurrent.futures import ThreadPoolExecutor

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.store import WorkspaceStore
from agent_runtime.workspace_admin import create_workspace, WorkspaceCreationRefused
from agent_runtime.workspace_admin import remove_workspace


def test_concurrent_replay_uses_existing_store_and_never_changes_selection():
    store = WorkspaceStore()
    original = store.create(name="Operator workspace")
    store.set_active(original.id)
    def create(_):
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "create", "method": "runtime.workspace.create",
          "params": {"name": "Discussion workspace", "idempotency_key": "one-gesture"}})["result"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(create, range(4)))
    assert rows == [rows[0]] * 4
    assert store.get(rows[0]["id"]).name == "Discussion workspace"
    assert len(store.list_all()) == 2
    assert store.active_id() == original.id
    with pytest.raises(WorkspaceCreationRefused, match="idempotency_conflict"):
        create_workspace("Another name", "one-gesture")


def test_deleted_workspace_is_never_recreated_by_a_late_retry():
    store = WorkspaceStore()
    created, _row, _warnings = create_workspace("Temporary", "old-request")
    remove_workspace(created.id)
    with pytest.raises(WorkspaceCreationRefused, match="workspace_creation_unresolved"):
        create_workspace("Temporary", "old-request")
    assert store.list_all() == []


def test_interrupted_creation_does_not_guess_whether_creation_was_admitted(monkeypatch):
    def interrupted(*args, **kwargs):
        raise OSError("Interrupted before workspace write")
    with monkeypatch.context() as patch:
        patch.setattr(WorkspaceStore, "create", interrupted)
        with pytest.raises(OSError):
            create_workspace("Preserve uncertainty", "interrupted")
    with pytest.raises(WorkspaceCreationRefused, match="workspace_creation_unresolved"):
        create_workspace("Preserve uncertainty", "interrupted")
    assert not WorkspaceStore().list_all()


def test_archived_creation_is_not_presented_as_an_available_workspace():
    store = WorkspaceStore()
    created, _row, _warnings = create_workspace("Old workspace", "archived")
    store.archive(created.id)
    with pytest.raises(WorkspaceCreationRefused, match="workspace_archived"):
        create_workspace("Old workspace", "archived")
    assert store.get(created.id).archived


# ── the argv verb's contract (row: widen runtime.workspace.create) ─────────

import json
from types import SimpleNamespace

from agent_runtime.workspace_admin import workspace_create as wc
from agent_runtime.serve_methods import ERR_CONFLICT, ERR_INVALID_PARAMS
from agent_runtime.store import RealmStore


def _rpc(params, rid="create"):
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": rid, "method": "runtime.workspace.create", "params": params})


def test_create_inside_the_active_realm_joins_it_and_activates():
    realm = RealmStore().create(name="Active realm")
    RealmStore().set_active(realm.id)
    result = _rpc({"name": "Joined", "idempotency_key": "join-1", "realm_id": realm.id})["result"]
    assert result["realm_id"] == realm.id
    assert result["id"] in RealmStore().get(realm.id).workspace_ids
    assert WorkspaceStore().active_id() == result["id"]
    assert result["warnings"] == []


def test_create_inside_an_inactive_realm_joins_but_never_moves_the_selection():
    active = RealmStore().create(name="Active realm")
    RealmStore().set_active(active.id)
    other = RealmStore().create(name="Other realm")
    before = WorkspaceStore().active_id()
    result = _rpc({"name": "Elsewhere", "idempotency_key": "join-2", "realm_id": other.id})["result"]
    assert result["id"] in RealmStore().get(other.id).workspace_ids
    assert WorkspaceStore().active_id() == before


def test_template_scopes_feed_the_create_and_ride_the_row():
    template = WorkspaceStore().create(name="Golden", agent_ids=["dev"], isolation="hard", max_concurrent_lanes=3)
    result = _rpc({"name": "Copied", "idempotency_key": "tpl-1", "template_workspace_id": template.id,
                   "copy_scopes": ["agents", "settings"]})["result"]
    created = WorkspaceStore().get(result["id"])
    assert created.agent_ids == ["dev"]
    assert (created.isolation, created.max_concurrent_lanes) == ("hard", 3)
    assert result["template_workspace_id"] == template.id
    assert result["copy_scopes"] == ["agents", "settings"]


@pytest.mark.parametrize("scopes, agents, desks", [(["agents"], 2, 0), (["office"], 0, 1), (None, 2, 1)])
def test_copied_agents_are_new_instances(scopes, agents, desks):
    """Copy agents places each agent of the source once more: its own instance, no chat, the source untouched. Without
    it the layout brings desks and no agent. A name the person gave one comes along, numbered as any second one."""
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.office import OfficeStore
    from agent_runtime.vocabulary import AgentPersona

    def call(method, **params):
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params})["result"]

    def placed(workspace_id):
        return {row.id: row for row in PersonaInstanceStore().list_all() if row.workspace_id == workspace_id}

    def standing(workspace_id):
        return {(item.item_id, item.kind, tuple(item.position))
                for actor in OfficeStore().scan_actors(workspace_id).actors for item in actor.items}

    AgentStore().save(AgentPersona(id="qa", display_name="QA Agent", role="qa"))
    source = WorkspaceStore().create(name="Golden")
    for n in (1, 2):
        call("runtime.agent.place", persona_id="qa", workspace_id=source.id, idempotency_key=f"seat-{n}",
             position=[n, 5.0])
    renamed = next(iter(placed(source.id)))
    PersonaInstanceStore().update_profile(renamed, display_name="Scout")
    call("runtime.office.upsert", workspace_id=source.id, actor={
        "persona_id": "desk_aaaaaaaa", "actor_kind": "furniture", "items": [
            {"item_id": "desk_aaaaaaaa", "persona_id": "desk_aaaaaaaa", "kind": "desk", "position": [9.0, 9.0]}]})
    before = placed(source.id), standing(source.id)

    made = _rpc({"name": "Second", "idempotency_key": "copy-1", "template_workspace_id": source.id,
                 **({"copy_scopes": scopes} if scopes else {})})["result"]

    copies = placed(made["id"])
    assert made["warnings"] == [] and len(copies) == made["agents"] == agents
    assert (placed(source.id), standing(source.id)) == before
    assert {(row.persona_id, row.default_chat_session_id) for row in copies.values()} <= {("qa", None)}
    # MUTATION: leave the given name behind in ``_place_copies`` and the copy is called "QA Agent · 3".
    assert sum(row.display_name == "Scout · 2" for row in copies.values()) == (1 if agents else 0)
    here = standing(made["id"])
    assert {key for key, kind, _ in here if kind == "agent"} == set(copies)
    assert [at for _, kind, at in here if kind == "desk"] == [(9.0, 9.0)] * desks
    if scopes is None:
        assert {at for _, kind, at in here if kind == "agent"} == {(1.0, 5.0), (2.0, 5.0)}


@pytest.mark.parametrize("skills", [["local/web", "realm/other/tables"], [], None])
def test_a_copied_agent_keeps_its_own_model_and_skills(skills):
    """MUTATION: drop ``_keep_own_settings``, or its ``clear_skills``, and the copy runs on the agent's settings."""
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.vocabulary import AgentPersona

    store, model = PersonaInstanceStore(), {"provider": "anthropic", "model": "claude-x", "reasoning_effort": "high"}
    AgentStore().save(AgentPersona(id="qa", display_name="QA Agent", role="qa"))
    source = WorkspaceStore().create(name="Golden")
    for seat in ("own", "plain"):
        serve_rpc.handle_request({"jsonrpc": "2.0", "id": seat, "method": "runtime.agent.place", "params": {
            "persona_id": "qa", "workspace_id": source.id, "idempotency_key": seat}})
    own, _plain = (row for row in store.list_all() if row.workspace_id == source.id)
    own = store.update_profile(own.id, **model, **(
        {"skills": skills} if skills else {"clear_skills": True} if skills == [] else {}))

    def settings(row):
        return row.provider, row.model, row.api_mode, row.reasoning_effort, row.skill_overrides

    made = _rpc({"name": "Second", "idempotency_key": "copy-3", "template_workspace_id": source.id})["result"]
    copies = [settings(row) for row in store.list_all() if row.workspace_id == made["id"]]
    assert made["warnings"] == [] and settings(store.get(own.id)) == settings(own)
    assert sorted(copies, key=str) == sorted([settings(own), (None,) * 5], key=str)
    assert settings(own)[4] == skills


@pytest.mark.parametrize("name, store_fails", [("S" * 118, False), ("Scout", True)])
def test_what_cannot_be_copied_is_named_and_the_rest_comes(name, store_fails, monkeypatch):
    """One agent is refused and one name cannot be given: the workspace and the other agents come.
    MUTATION: drop the ``try`` round the name, or count the roster (it names all three) as the agents that came."""
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.agents.locations import agent_path
    from agent_runtime.vocabulary import AgentPersona

    agents = ("gone", "named", "qa")
    source = WorkspaceStore().create(name="Golden", agent_ids=list(agents))
    for agent in agents:
        AgentStore().save(AgentPersona(id=agent, display_name=agent.title(), role="qa"))
        serve_rpc.handle_request({"jsonrpc": "2.0", "id": agent, "method": "runtime.agent.place", "params": {
            "persona_id": agent, "workspace_id": source.id, "idempotency_key": agent}})
    seats = {row.persona_id: row.id for row in PersonaInstanceStore().list_all() if row.workspace_id == source.id}
    PersonaInstanceStore().update_profile(seats["named"], display_name=name)
    agent_path("gone").unlink()
    if store_fails:
        def damaged(*_args, **_fields):
            raise OSError("damaged record")
        monkeypatch.setattr(PersonaInstanceStore, "update_profile", damaged)
    made = _rpc({"name": "Second", "idempotency_key": "copy-2", "template_workspace_id": source.id})["result"]
    assert {(said["code"], said["persona_instance_id"], said["display_name"]) for said in made["warnings"]} == {
        ("agent_copy_failed", seats["gone"], "Gone"), ("agent_name_not_copied", seats["named"], name)}
    copies = [row for row in PersonaInstanceStore().list_all() if row.workspace_id == made["id"]]
    assert made["agents"] == 2 and {row.persona_id for row in copies} == {"named", "qa"}
    assert not any(row.display_name.startswith("S") for row in copies)


def test_a_refused_template_does_not_burn_the_key():
    refused = _rpc({"name": "Late", "idempotency_key": "tpl-2", "template_workspace_id": "ws_missing"})
    assert refused["error"]["data"]["reason"] == "template_workspace_not_found"
    WorkspaceStore().create(name="Now here", workspace_id="ws_missing")
    result = _rpc({"name": "Late", "idempotency_key": "tpl-2", "template_workspace_id": "ws_missing"})["result"]
    assert result["template_workspace_id"] == "ws_missing"


def test_an_unknown_realm_is_refused_by_name():
    refused = _rpc({"name": "Nowhere", "idempotency_key": "realm-x", "realm_id": "realm_missing"})
    assert refused["error"]["data"]["reason"] == "realm_not_found"
    assert WorkspaceStore().list_all() == []


def test_archived_destination_refuses_without_spending_the_creation_key():
    realms = RealmStore()
    destination = realms.create(name="Drafts")
    realms.archive(destination.id)
    params = {"name": "Plan", "idempotency_key": "after-archive", "realm_id": destination.id}

    refused = _rpc(params)["error"]
    assert refused["code"] == ERR_CONFLICT
    assert refused["data"]["reason"] == "realm_archived"
    assert WorkspaceStore().list_all(include_archived=True) == []
    assert realms.get(destination.id).workspace_ids == []

    realms.unarchive(destination.id)
    workspace_id = _rpc(params)["result"]["id"]
    assert _rpc(params)["result"]["id"] == workspace_id
    assert WorkspaceStore().get(workspace_id).realm_id == destination.id
    assert realms.get(destination.id).workspace_ids == [workspace_id]


def test_argv_previews_an_archived_destination_but_refuses_to_write_it(capsys):
    from hermes_cli.harness_parts.workspace_commands import _cmd_workspace_create

    realm = RealmStore().create(name="Closed")
    RealmStore().archive(realm.id)
    args = SimpleNamespace(name="Plan", realm=realm.id, agent=[], blueprint=None, isolation=None,
                           max_lanes=None, from_workspace=None, copy=None, dry_run=True)
    assert _cmd_workspace_create(args) == 0
    assert json.loads(capsys.readouterr().out)["realm_id"] == realm.id
    args.dry_run = False
    from hermes_cli.harness_parts.errors import emit_harness_error

    with pytest.raises(WorkspaceCreationRefused) as refused:
        _cmd_workspace_create(args)
    assert emit_harness_error(refused.value, args=args) != 0
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "realm_archived"
    assert not WorkspaceStore().list_all(include_archived=True)
    assert not RealmStore().get(realm.id).workspace_ids


@pytest.mark.parametrize("params", [
    {"copy_scopes": ["office"]},
    {"template_workspace_id": "ws_t", "copy_scopes": ["office", "nonsense"]},
    {"template_workspace_id": "ws_t", "copy_scopes": "office"},
    {"surprise": 1},
])
def test_malformed_widened_params_are_invalid(params):
    WorkspaceStore().create(name="T", workspace_id="ws_t")
    refused = _rpc({"name": "Bad", "idempotency_key": "bad", **params})
    assert refused["error"]["code"] == ERR_INVALID_PARAMS
    assert len(WorkspaceStore().list_all()) == 1


def test_replaying_a_widened_request_answers_the_same_row_and_a_changed_one_conflicts():
    realm = RealmStore().create(name="R")
    first = _rpc({"name": "Once", "idempotency_key": "replay", "realm_id": realm.id})["result"]
    again = _rpc({"name": "Once", "idempotency_key": "replay", "realm_id": realm.id})["result"]
    assert again["id"] == first["id"]
    changed = _rpc({"name": "Once", "idempotency_key": "replay"})
    assert changed["error"]["data"]["reason"] == "idempotency_conflict"


def test_the_argv_verb_and_the_method_reach_one_implementation(monkeypatch):
    from hermes_cli.harness_parts import workspace_commands

    realm = RealmStore().create(name="Shared")
    seen = []
    real_apply = wc.apply_workspace_create

    def spy(plan, **kwargs):
        seen.append((plan.name, plan.realm_id))
        return real_apply(plan, **kwargs)

    monkeypatch.setattr(wc, "apply_workspace_create", spy)
    monkeypatch.setattr(workspace_commands, "emit_envelope", lambda *a, **k: None)
    args = SimpleNamespace(name="Argv", realm=realm.id, agent=[], blueprint=None, isolation=None,
                           max_lanes=None, from_workspace=None, copy=None, dry_run=False)
    assert workspace_commands._cmd_workspace_create(args) == 0
    _rpc({"name": "Method", "idempotency_key": "shared", "realm_id": realm.id})
    assert seen == [("Argv", realm.id), ("Method", realm.id)]


def test_a_create_whose_id_the_realm_deleted_lifts_it_off_the_ledger():
    """RT-REALM-OWNER-RECORD-LISTS-A-WORKSPACE-IT-DELETED: the id is minted from the idempotency key, so a
    fixed-key caller (the QA seed) re-creates an id the realm's ledger holds. The realm then lists it shared
    AND removed, and its owner's publish ships neither. Mutation: drop the lift in ``_join_realm`` -> the id
    stays on ``deleted_workspace_ids`` and no lift is active, red."""
    import hashlib

    from tests._downstream._seams import active_workspace_lifts

    realm = RealmStore().create(name="Shared realm")
    reborn = "ws_" + hashlib.sha256(b"qa-fixture-seed").hexdigest()[:32]
    held = RealmStore().get(realm.id)
    held.deleted_workspace_ids.append(reborn)
    RealmStore().save(held)
    result = _rpc({"name": "QA Fixture", "idempotency_key": "qa-fixture-seed", "realm_id": realm.id})["result"]
    assert result["id"] == reborn
    after = RealmStore().get(realm.id)
    assert reborn in after.workspace_ids
    assert reborn not in after.deleted_workspace_ids
    assert [lift.workspace_id for lift in active_workspace_lifts(after)] == [reborn]
