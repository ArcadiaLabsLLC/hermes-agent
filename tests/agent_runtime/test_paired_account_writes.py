"""A paired device changes a server realm's workspace, realm or agent only where its account may publish that realm.

Rows RT-PKG-A-WORKSPACE-OR-REALM-CHANGE-FROM-A-PAIRED-DEVICE-ANSWERS-ONLY-WHAT-ITS-ACCOUNT-MAY-CHANGE and
RT-PKG-A-PAIRED-ACCOUNT-CHANGES-NO-LOCAL-AGENTS-MODEL-PROFILE-SKILLS-OR-PERMISSIONS (its server-realm half). Through
the dispatcher, on ``test_read_accounts``' stores: STRANGER is no member; MEMBER may pull, and publish once ``world``
says so.
"""

from __future__ import annotations

import dataclasses
import subprocess
from contextlib import closing

import pytest

from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE, COMPUTER_GRANT_ACCOUNT, RpcCaller
from persistence.conversation.sessions import NewSession
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - the fixtures
    MEMBER, STRANGER, TEAM, _context, call, dev_persona, qa_persona, result, world)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE

#: The device store's own reader, which ``world`` stands in for.
DEVICE_IDENTITY = caller_scope.device_identity

#: verb -> what a call names of the team realm: its workspace, its realm or its agent.
W, R, A = {"workspace_id": TEAM}, {"realm_id": "<realm>"}, {"persona_instance_id": "<team>"}
WRITES = {
    "runtime.persona.instance.set_model": {**A, "model": "m", "provider": "openrouter"},
    "runtime.persona.instance.update_profile": {**A, "current_chat_goal": "taken"},
    "runtime.persona.permission.set": {"persona_id": "dev", "session_id": "sess_team", "mode": "unrestricted"},
    "runtime.persona.toolset.approve": {"persona_id": "dev", "toolset": "web", "mode": "revoke"},
    "runtime.persona.instance.slots.set": A,
    "runtime.persona.instance.recall.set": {**A, "enabled": True},
    "runtime.operator.conversation.model.select": {**A, "scope": "agent_default"},
    "runtime.character.appearance.set": {"kind": "instance", "id": "<team>"},
    "runtime.character.assignment.set": {"kind": "instance", "id": "<team>"},
    "runtime.character.assignment.restore_previous": {"kind": "instance", "id": "<team>"},
    "runtime.agent.create": {**W, "persona_id": "dev"},
    "runtime.agent.place": {**W, "persona_id": "dev"},
    "runtime.agent.retire": A,
    "runtime.agent.duplicate": {"persona_id": "dev", "instance_id": "<team>"},
    "runtime.agent.delete": {"persona_id": "dev"},
    "runtime.agent.edit.preview": {"subject": {}, "copy": W},
    "runtime.workspace.create": {**R, "name": "in", "idempotency_key": "k"},
    "runtime.workspace.rename": {**W, "name": "taken"},
    "runtime.workspace.unarchive": W,
    "runtime.workspace.move_realm": {"workspace_id": WORKSPACE, **R},
    "runtime.workspace.slots.declare": W,
    "runtime.workspace.category.set": W,
    "runtime.workspace.chat.share": W,
    "runtime.workspace.skills.add": W,
    "runtime.workspace.skills.remove": W,
    "runtime.office.upsert": W,
    "runtime.office.remove": W,
    "runtime.office.resolve_conflict": W,
    "runtime.level.set": W,
    "runtime.level.clear": W,
    "runtime.realm.set_default": R,
    "runtime.realm.archive": R,
    "runtime.realm.unarchive": R,
    "runtime.realm.agents.set": R,
    "runtime.realm.skills.share": R,
    "runtime.realm.skills.sync": R,
    "runtime.realm.publishing.push": R,
    "runtime.realm.sync.pull": R,
    "runtime.realm.sync.publish": R,
    "runtime.realm.sync.revert": R,
    "runtime.realm.sync.resolve": R,
}


def _reason(frame):
    return frame.get("error", {}).get("data", {}).get("reason")


def _send(account, method, params, **context):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                    dataclasses.replace(_context(account), **context))


@pytest.fixture
def publishes_later(monkeypatch):
    return lambda: monkeypatch.setattr(realm_membership, "_request_json", lambda method, url, **kw: (200, {"allowed": True}))


@pytest.fixture
def publishes(publishes_later):
    publishes_later()


def test_a_change_needs_the_accounts_publish_right(world, publishes_later):  # noqa: F811
    """Every verb on one ``world``: a refused call changed nothing if a member who may publish still finds it whole."""
    ids = {"<realm>": world["realm"], "<team>": world["team"]}
    told = {}
    for method, named in WRITES.items():
        params = {key: ids.get(value, value) if isinstance(value, str) else value for key, value in named.items()}
        # A member who may only pull reads the realm and changes nothing in it either.
        told[method] = [_reason(_send(account, method, params)) for account in (STRANGER, MEMBER)]
        world["backend"]["up"] = False
        told[method].append(_reason(_send(MEMBER, method, params)))
        world["backend"]["up"] = True
    refused = {method: ["not_found", "not_found", "membership_unavailable"] for method in WRITES}
    # An add says why to a member who reads the realm; a stranger still learns nothing.
    for add in ("runtime.agent.create", "runtime.agent.place"):
        refused[add] = ["not_found", "role_insufficient", "membership_unavailable"]
    refused["runtime.persona.toolset.approve"] = ["persona_not_found", "persona_not_found", "membership_unavailable"]
    assert {method: reasons for method, reasons in told.items() if reasons != refused[method]} == {}
    publishes_later()
    assert result(MEMBER, "runtime.workspace.rename", workspace_id=TEAM, name="Still here")["name"] == "Still here"
    assert result(MEMBER, "runtime.persona.instance.set_model", persona_instance_id=world["team"], model="m",
                  provider="openrouter")["applied"] is True


def test_a_switch_is_refused_through_another_persona_of_the_profile(world, publishes_later):  # noqa: F811
    """``qa`` has no agent of the team; the switch would hold for the team's ``dev``, on the same profile."""
    switch = {"persona_id": "qa", "toolset": "web", "mode": "revoke"}
    assert [_reason(_send(account, "runtime.persona.toolset.approve", switch)) for account in (STRANGER, MEMBER)] == [
        "persona_not_found"] * 2
    assert result(None, "runtime.persona.toolset.list", persona_id="dev")["toolsets"] == result(
        None, "runtime.persona.toolset.list", persona_id="qa")["toolsets"]
    publishes_later()
    result(MEMBER, "runtime.persona.toolset.approve", **switch)
    web = next(row for row in result(None, "runtime.persona.toolset.list", persona_id="dev")["toolsets"]
               if row["toolset"] == "web")
    assert web["off_by"] == "person"


def test_every_declared_change_is_tested():
    serve_rpc.method_names()
    assert set(WRITES) == {name for name, fn in serve_rpc._METHODS.items() if getattr(fn, "changes", ())}


def test_the_operator_and_a_member_who_may_publish_change_it(world, publishes):  # noqa: F811
    for account in (None, MEMBER):
        name = f"Named by {account}"
        assert result(account, "runtime.workspace.rename", workspace_id=TEAM, name=name)["name"] == name
        assert result(account, "runtime.persona.instance.set_model", persona_instance_id=world["team"], model="m",
                      provider="openrouter")["applied"] is True
    assert _reason(call(STRANGER, "runtime.workspace.rename", workspace_id=TEAM, name="taken")) == "not_found"


def test_a_task_goes_to_no_agent_the_account_may_not_see(world):  # noqa: F811
    from agent_runtime.work.boards.model import WorkScope
    from tests.agent_runtime.test_read_accounts import _install

    install, told = {"install_id": _install()}, iter(range(99))
    board = {**install, "owner": WorkScope(_install(), WORKSPACE).owner}

    def ask(account, verb, **params):
        built = []
        _send(account, "runtime.work." + verb, params, spawn_reply=lambda build: built.append(build) or True)
        return built[0]()

    def write(account, verb, **params):
        return ask(account, verb, **board, request_id=f"r{next(told)}", **params)

    def reasons(account, agent):
        """A new task for *agent*, one given to it, one it is to take, and the list of its own."""
        who = f"persona:{agent}"
        return [_reason(frame) for frame in (
            write(account, "start", title="For it", assignee=who), write(account, "assign", **task, assignee=who),
            write(account, "claim", **task, who=who), ask(account, "list", **install, kind="agent", assignee=who))]

    assert "result" in write(None, "create_brain")
    made = write(None, "start", title="Whose")["result"]["task"]
    task = {"task_id": made["id"], "slot": made["slot"]}
    # An agent of the team is one there is not.
    assert reasons(STRANGER, world["team"]) == reasons(STRANGER, "personainst_ghost") == ["assignee_unknown"] * 4
    # No serve is behind these calls, so a claim that is allowed finds nobody to start its turn.
    allowed = [None, None, "door_unbound", None]
    assert reasons(STRANGER, world["local"]) == reasons(MEMBER, world["team"]) == reasons(None, world["team"]) == allowed
    world["backend"]["up"] = False
    assert reasons(MEMBER, world["team"]) == ["work_unavailable"] * 4


def test_a_skill_is_copied_only_out_of_a_realm_the_account_may_read_and_its_link_told_to_no_other(world, tmp_path):  # noqa: F811
    from agent_runtime.realm_git import realm_skills_dir
    from agent_runtime.store import RealmStore
    from tests.agent_runtime.realm_reviews import reviewed

    store, places = RealmStore(), []
    for realm in (store.get(world["realm"]), store.create(name="Mine")):
        realm.sync_manifest_ref = str(tmp_path / realm.id)
        subprocess.run(["git", "init", "-q", realm.sync_manifest_ref], check=True)
        places.append(realm_skills_dir(store.save(realm)))
    (places[0] / "review").mkdir(parents=True)
    (places[0] / "review" / "SKILL.md").write_text("---\nname: review\n---\nx\n", encoding="utf-8")

    def share(account, skill="review"):
        method, pointer = "runtime.realm.skills.share", f"realm/{world['realm']}/{skill}"
        return _send(account, method, reviewed(method, {"realm_id": realm.id, "pointer": pointer},
                                               lambda name, **sent: _send(account, "runtime.realm." + name, sent)))

    refused = [share(STRANGER), share(STRANGER, "absent"), share(MEMBER, "absent")]
    assert refused[0] == refused[1] == refused[2] and _reason(refused[0]) == "skill_not_found"
    assert not (places[1] / "review").exists()
    world["backend"]["up"] = False
    assert _reason(share(MEMBER)) == "membership_unavailable"
    world["backend"]["up"] = True
    answer = share(MEMBER)
    assert "result" in answer, answer
    assert (places[1] / "review" / "SKILL.md").is_file()

    # A copy of the owner's own skill is told to nobody else.
    from agent_runtime.realm_kit import note_skill_origin
    from agent_runtime.vocabulary import SkillPointer
    (places[1] / "own").mkdir()
    (places[1] / "own" / "SKILL.md").write_text("---\nname: own\ndescription: x\n---\nx\n", encoding="utf-8")
    note_skill_origin(realm.id, "own", SkillPointer("own", None), "then")
    assert "local/own" in str(serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "runtime.skills.links.list", "params": {}})["result"]["links"])
    assert _reason(_send(MEMBER, "runtime.realm.skills.settle", {"realm_id": realm.id, "pointer": "local/own"})) == "scope_denied"
    assert _reason(_send(MEMBER, "runtime.realm.files.looked",
                         {"realm_id": realm.id, "place": "realm", "files": {"a.md": "0" * 64}})) == "scope_denied"

    # The link names the first realm, so only who may read that realm hears of it, or that it changed.
    def linked(account):
        answer = _send(account, "runtime.skills.links.list", {"client_scope": account})["result"]
        return [link["state"] for link in answer["links"]], answer["complete"]

    assert (linked(MEMBER), linked(STRANGER)) == ((["same"], True), ([], True))
    manifest = places[0] / "review" / "SKILL.md"
    manifest.write_text(manifest.read_text(encoding="utf-8") + "more\n", encoding="utf-8")
    ready = {account: reviewed("runtime.realm.skills.sync", {
        "realm_id": realm.id, "pointer": f"realm/{world['realm']}/review"}, lambda name, **sent: _send(
            account, "runtime.realm." + name, sent)) for account in (STRANGER, MEMBER)}
    assert ready[STRANGER]["expected_link_revision"] == "unavailable"  # shown nothing
    assert _reason(_send(STRANGER, "runtime.realm.skills.sync", ready[STRANGER])) == "skill_not_found"
    world["backend"]["up"] = False
    assert linked(MEMBER) == ([], False)
    # The right is asked again at the press, not only at the preview.
    assert _reason(_send(MEMBER, "runtime.realm.skills.sync", ready[MEMBER])) == "membership_unavailable"
    world["backend"]["up"] = True
    assert "result" in _send(MEMBER, "runtime.realm.skills.sync", ready[MEMBER])
    assert "more" in (places[1] / "review" / "SKILL.md").read_text(encoding="utf-8")


def test_no_other_spelling_reaches_it(world):  # noqa: F811
    for spelled in (f" {TEAM} ", f".{TEAM}."):
        assert "error" in call(STRANGER, "runtime.office.upsert", workspace_id=spelled, actor={})
        assert _reason(call(STRANGER, "runtime.workspace.rename", workspace_id=spelled, name="taken")) == "not_found"
    assert _reason(call(STRANGER, "runtime.agent.retire", persona_instance_id=world["alias"])) == "not_found"
    # Naming no realm lands a new workspace in the default one.
    result(None, "runtime.realm.set_default", realm_id=world["realm"])
    assert _reason(call(STRANGER, "runtime.workspace.create", name="in", idempotency_key="k")) == "not_found"


def test_a_realm_with_no_record_is_the_own_accounts_alone(world, monkeypatch):  # noqa: F811
    """A realm's record that is gone: whose its workspaces were is known to nobody here."""
    from agent_runtime.store import WorkspaceStore

    kept = WorkspaceStore().get(TEAM)
    kept.realm_id = "realm_with_no_record"
    WorkspaceStore().save(kept)
    for method, named in (("runtime.workspace.rename", {"workspace_id": TEAM, "name": "taken"}),
                          ("runtime.agent.retire", {"persona_instance_id": world["team"]}),
                          ("runtime.agent.place", {"workspace_id": TEAM, "persona_id": "dev", "idempotency_key": "k"}),
                          ("runtime.workspace.move_realm", {"workspace_id": TEAM, "realm_id": world["realm"]}),
                          ("runtime.level.get", {"workspace_id": TEAM})):
        assert _reason(call(STRANGER, method, **named)) == "not_found", method
    assert result(None, "runtime.workspace.rename", workspace_id=TEAM, name="Here")["name"] == "Here"
    monkeypatch.setattr("agent_runtime.devices.on_own_account", lambda *_a, **_k: True)
    assert result(MEMBER, "runtime.workspace.rename", workspace_id=TEAM, name="Mine")["name"] == "Mine"
    assert result(MEMBER, "runtime.agent.place", workspace_id=TEAM, persona_id="dev",
                  idempotency_key="k")["workspace_id"] == TEAM


def test_a_credential_sent_with_the_call_proves_nothing(world, publishes):  # noqa: F811
    """It names the server that vouches for it, so its sender could vouch for itself."""

    forged = dict(realm_id=world["realm"], api_base="https://stranger.invalid", api_token="t", git_authorization="t",
                  git_url="https://stranger.invalid/g", expires_at="2099-01-01T00:00:00Z", schema_version=1)
    assert _reason(call(STRANGER, "runtime.workspace.category.set", workspace_id=TEAM, category="design", shared=True,
                        issued_at="2026-12-21T00:00:00Z", credential=forged)) == "not_found"


def test_the_backend_is_asked_off_the_reader_lane(world, publishes):  # noqa: F811
    handed = []
    frame = _send(MEMBER, "runtime.workspace.rename", {"workspace_id": TEAM, "name": "Later"},
                  spawn_reply=lambda build: handed.append(build) or True)
    assert frame is serve_rpc.DEFERRED and handed[0]()["result"]["name"] == "Later"


ACCOUNT = "acct-0123456789abcdef"


def _paired(scope, *, device="acctdev_phone", introduced=True):
    """A device paired as this namespace pairs one, ``(context, record)``: through the account's introduction, or
    with a code typed at the computer."""

    from agent_runtime.devices import (
        hello_fields, lookup_device, mint_pairing_code, peer_store_root, redeem_pairing_code)

    root, mine = peer_store_root(), hello_fields()
    code = mint_pairing_code(root, name="phone", client_scope=scope, for_machine_id=mine["machine_id"],
                             for_device_id=device if introduced else None)
    record = lookup_device(root, redeem_pairing_code(root, code.code, **mine).device_id)
    return RpcContext(connection_key=record.device_id, caller=RpcCaller(
        kind=CALLER_DEVICE, device_id=record.device_id, device_tier=record.tier, device_kind=record.kind,
        machine_id=record.machine_id, transport="gateway"))


def _in_namespace(monkeypatch, namespace):
    # The process's own stamp; the environment's would need a whole namespace laid out on disk.
    import agent_runtime.devices

    monkeypatch.setattr(agent_runtime.devices, "own_namespace", lambda: namespace, raising=False)


@pytest.fixture
def account(world, monkeypatch):  # noqa: F811
    """An account's own namespace, its devices read from the real store, with no realm credential and no backend."""

    def asked(*_a, **_k):
        raise AssertionError("the backend was asked")

    monkeypatch.setattr(caller_scope, "device_identity", DEVICE_IDENTITY)
    _in_namespace(monkeypatch, ACCOUNT)
    monkeypatch.delenv(realm_membership.CREDENTIAL_ENV_VAR)
    monkeypatch.setattr(realm_membership, "_request_json", asked)
    return world


def _saved(chat):
    """The chat's row, which names no account: any account's to use."""
    with closing(chat_store()) as db:
        db.sessions.create(NewSession(session_id=chat, source="mission_chat"))


def _rename(context, **more):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.workspace.rename",
                                     "params": {"workspace_id": TEAM, "name": "Mine", **more}}, context)


@pytest.mark.parametrize("namespace", [ACCOUNT, ACCOUNT + "-dev"])
def test_the_accounts_own_device_changes_a_shared_realm_as_its_computer_does(account, monkeypatch, namespace):
    _in_namespace(monkeypatch, namespace)
    device = _paired(MEMBER)
    _saved("sess_team")
    assert _rename(device)["result"]["name"] == "Mine"
    allowed = serve_rpc.handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "runtime.persona.permission.set",
        "params": {"persona_id": "dev", "session_id": "sess_team", "mode": "read_only", "reason": "mine"}}, device)
    assert allowed["result"]["permission"]["mode"] == "read_only"


def test_a_device_not_proven_on_the_namespaces_account_is_still_asked(account, monkeypatch):
    from agent_runtime.devices import peer_store_root, revoke_device

    typed = _paired(STRANGER, introduced=False)  # a code typed at the computer: no account vouched for it
    assert _reason(_rename(typed)) == "not_found"
    mine = _paired(MEMBER)
    assert _rename(mine)["result"]["name"] == "Mine" and _reason(_rename(typed)) == "not_found"
    # An account named by the call is never the proof: only the bound one is, and another is refused.
    assert _reason(_rename(typed, client_scope=MEMBER)) == "device_account_mismatch"
    # The machine is the row's: another one holding the same id is not that device.
    moved = dataclasses.replace(mine, caller=dataclasses.replace(mine.caller, machine_id="mach_elsewhere"))
    assert _reason(_rename(moved)) == "not_found"
    for namespace in ("base", "stagec-smoke"):  # the base root and a profile's namespace belong to no account
        _in_namespace(monkeypatch, namespace)
        assert _reason(_rename(mine)) == "not_found"
    _in_namespace(monkeypatch, ACCOUNT)
    # Two accounts' devices introduced here: which is the namespace's cannot be told, so neither passes unasked.
    other = _paired(STRANGER, device="acctdev_other")
    assert _reason(_rename(other)) == _reason(_rename(mine)) == "not_found"
    revoke_device(peer_store_root(), other.caller.device_id)
    assert _rename(mine)["result"]["name"] == "Mine"


def test_a_computer_on_the_phones_own_account_changes_it_only_while_the_grant_is_current(account):
    import types

    live = {"now": True}
    binding = types.SimpleNamespace(scope_for=lambda computer, grant: MEMBER, current=lambda: live["now"])
    computer = RpcContext(connection_key="pc", computer_binding=binding, caller=RpcCaller(
        kind=CALLER_COMPUTER, computer_id="pc", computer_grant=COMPUTER_GRANT_ACCOUNT, transport="gateway"))
    assert _rename(computer)["result"]["name"] == "Mine"
    live["now"] = False
    assert "error" in _rename(computer)


def test_a_local_agents_chat_permission_stays_open_to_a_paired_device(world):  # noqa: F811
    _saved("sess_local")
    set_ = result(STRANGER, "runtime.persona.permission.set", persona_id="dev", session_id="sess_local",
                  mode="read_only", reason="x")
    assert set_["permission"]["mode"] == "read_only"
