"""A read about a workspace answers only what the asking account may read (owner ruling 2026-12-18).

Row RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE. Through the dispatcher, real
stores: a local workspace any paired account reads, and a workspace in a server realm whose live membership the
backend answers (stood in at its one HTTP call). MEMBER holds a credential and the backend's ``pull``; STRANGER
holds none. A paired device never names its account: the dispatcher injects the one its pairing bound.
"""

from __future__ import annotations
from agent_runtime.chat_binding import add_instance

import dataclasses
import json
from types import SimpleNamespace

import pytest

from agent_runtime.chat_history.messages import ArtifactReader
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller
from tests.agent_runtime.realm_reviews import reviewed
from tests.agent_runtime.test_persona_instance_identity import _seed_row
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _seed_workspace
from agent_runtime.serve_methods.serve_rpc import method_names, method_tier
from tests.agent_runtime.asked_lanes import all_told
from tests.agent_runtime.test_serve_rpc_agent_create import dev_persona, qa_persona  # noqa: F401 - fixtures

MEMBER, STRANGER = "a" * 64, "b" * 64
TEAM, GHOST = "ws_team_reads", "ws_nobody_here"


def _context(account, emit=None):
    if account is None:
        return RpcContext(emit=emit, connection_key="op")
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id=account, device_tier="console",
                                       connection_key=account, transport="gateway"),
                      emit=emit, connection_key=account)


def call(account, method, emit=None, **params):
    frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method,
                                      "params": reviewed(method, params)}, _context(account, emit))
    return frame


def result(account, method, **params):
    frame = call(account, method, **params)
    assert "error" not in frame, frame
    return frame["result"]


@pytest.fixture
def world(tmp_path, monkeypatch, qa_persona, dev_persona):
    """A local workspace with ``local`` (steered by ``team``), and the server realm's workspace with ``team``."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.serve.socket import list_changes
    from agent_runtime.store import RealmStore, WorkspaceStore

    # These tests publish themselves; the thread that follows the event log would outlive them.
    monkeypatch.setattr(list_changes, "follow_list_moves", lambda: None)
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("device", device_id))
    _seed_workspace()
    _seed_workspace(TEAM)
    realm = RealmStore().create(name="Team", server_id="server")
    realm.workspace_ids = [TEAM]
    RealmStore().save(realm)
    team_ws = WorkspaceStore().get(TEAM)
    team_ws.realm_id = realm.id
    WorkspaceStore().save(team_ws)
    store = PersonaInstanceStore()
    team = add_instance(store, persona_id="dev", placement_id="team_agent_1", display_name="Team", workspace_id=TEAM)
    local = add_instance(store, persona_id="dev", placement_id="local_agent_1", display_name="Local",
                               workspace_id=WORKSPACE)
    local.steered_by = [team.id]
    store.update(local)
    # The team agent's chat, which every account here owns (the chat store's owner answer, stood in): its prompt
    # is still answered only to a reader of the team workspace.
    team.default_chat_session_id = "sess_team"
    store.update(team)
    loose = add_instance(store, persona_id="dev", placement_id="loose_agent_1", display_name="Placed nowhere")
    alias = _seed_row("persona_personainst_teamalias", persona_id="dev", display_name="Team alias")
    alias.workspace_id = TEAM
    store.update(alias)
    monkeypatch.setattr(ArtifactReader, "_owns", lambda self, session_id: session_id == "sess_team")
    credential = tmp_path / "bound.json"
    credential.write_text(json.dumps(dict(client_scope=MEMBER, realm_id=realm.id, api_base="https://example.invalid",
        api_token="test", git_authorization="test", git_url="https://example.invalid/test",
        expires_at="2099-01-01T00:00:00Z", schema_version=1)), encoding="utf-8")
    monkeypatch.setenv(realm_membership.CREDENTIAL_ENV_VAR, str(credential))
    backend = {"up": True}

    def backend_answer(method, url, **kw):
        if not backend["up"]:
            raise RealmSyncError("sync_remote_unreachable", "down", retryable=True)
        return 200, {"allowed": url.endswith("=pull")}

    monkeypatch.setattr(realm_membership, "_request_json", backend_answer)
    return {"realm": realm.id, "team": team.id, "local": local.id, "loose": loose.id,
            "alias": alias.id, "backend": backend}


def _single_reads(w):
    """(method, params about the team workspace's thing, the same params naming nothing). The agent's prompt
    section (``runtime.prompt_observability.agent``) answers only for a chat of the asker's own, so it is not here:
    ``test_artifact_authority``."""

    target = {"kind": "instance", "id": w["team"], "persona_id": "dev"}
    exact = lambda agent: {"targets": [{"kind": "instance", "persona_instance_id": agent}],
                           "install_id": _install()}
    return [
        ("runtime.workspace.get", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.steering", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.list", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.list", {"realm_id": w["realm"]}, {"realm_id": "realm_ghost"}),
        ("runtime.workspace.list", {"realm_id": w["realm"]}, {"realm_id": "realm_ghost"}),
        ("runtime.realm.get", {"realm_id": w["realm"]}, {"realm_id": "realm_ghost"}),
        ("runtime.office.get", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.workspace.skills.list", {"workspace_id": TEAM}, {"workspace_id": GHOST}),
        ("runtime.persona.instance.detail", {"instance_id": w["team"]}, {"instance_id": "personainst_ghost"}),
        ("runtime.realm.skills.list", {"realm_id": w["realm"], "workspace_id": None},
         {"realm_id": "realm_ghost", "workspace_id": None}),
        ("runtime.persona.instance.resolve", {"persona_instance_ids": [w["alias"]]},
         {"persona_instance_ids": ["persona_personainst_ghost"]}),
        ("runtime.character.portrait", target, dict(target, id="personainst_ghost")),
        ("runtime.persona.instance.resolve", exact(w["team"]), exact("personainst_ghost")),
        ("runtime.operator.conversation.skills", _agents_skills(w["team"]), _agents_skills("personainst_ghost")),
        ("runtime.provider.list", {"persona_instance_id": w["team"]}, {"persona_instance_id": "personainst_ghost"}),
        ("runtime.persona.instance.slots.show", {"persona_instance_id": w["team"]},
         {"persona_instance_id": "personainst_ghost"}),
        ("runtime.provider.usage", {"persona_instance_id": w["team"]}, {"persona_instance_id": "personainst_ghost"}),
    ]


def _agents_skills(agent):
    """An agent's skills, asked with no chat: the one call here a chat's owner check does not cover."""
    return {"install_id": _install(), "workspace_id": TEAM, "persona_id": "dev", "persona_instance_id": agent,
            "operation": "list"}


def _install():
    from agent_runtime.install_roots import ensure_install_identity
    from agent_runtime.install_roots import roots

    return ensure_install_identity(roots.store_root()).install_id


def _blind(frame, *values):
    """The frame with every id it was asked about made one placeholder: what a reader can tell apart."""

    text = json.dumps(frame, sort_keys=True, default=str)
    for value in sorted(set(values), key=len, reverse=True):
        text = text.replace(value, "<id>")
    return text


def test_a_stranger_reads_another_accounts_workspace_as_a_missing_one(world):
    # An agent placed in no workspace is in no server realm: like a local workspace's, every paired account's.
    for reader in (MEMBER, STRANGER, None):
        detail = result(reader, "runtime.persona.instance.detail", instance_id=world["loose"])
        assert detail["persona_instance"]["persona_instance_id"] == world["loose"]
    for method, about, nothing in _single_reads(world):
        member, stranger = call(MEMBER, method, **about), call(STRANGER, method, **about)
        operator = call(None, method, **about)
        missing = call(STRANGER, method, **nothing)
        asked = [str(value) for value in (*about.values(), *nothing.values()) if isinstance(value, str)]
        asked += [world["team"], world["loose"], world["alias"], "personainst_ghost", "persona_personainst_ghost"]
        # The member and the operator are answered; the stranger is told exactly what a missing id tells.
        assert _blind(stranger, *asked) == _blind(missing, *asked), method
        assert _blind(member, *asked) != _blind(missing, *asked) != _blind(operator, *asked), method


def test_lists_answer_only_the_readers_rows(world):
    names = lambda account: {row["id"] for row in result(account, "runtime.workspace.list")["workspaces"]}
    assert {WORKSPACE, TEAM} <= names(MEMBER) and TEAM in names(None)
    assert WORKSPACE in names(STRANGER) and TEAM not in names(STRANGER)
    unscoped = result(None, "runtime.workspace.list")
    assert unscoped["scope"]["kind"] == "install" and result(STRANGER, "runtime.workspace.list")["scope"]["kind"] == "account"
    realms = result(STRANGER, "runtime.realm.list")
    assert world["realm"] not in json.dumps(realms) and realms["complete"] is True
    assert world["realm"] in json.dumps(result(MEMBER, "runtime.realm.list"))
    assert "complete" not in result(None, "runtime.realm.list")
    _install()  # the directory names it
    for method in ("runtime.persona.instance.list", "runtime.persona.list", "runtime.agent.directory"):
        assert world["team"] in json.dumps(result(MEMBER, method)), method
        assert world["team"] not in json.dumps(result(STRANGER, method)), method
    assert TEAM not in json.dumps(result(STRANGER, "runtime.persona.list"))
    # The local agent's steering names its parent only to a reader of the parent's workspace.
    parents = lambda account: [p["persona_instance_id"] for row in result(
        account, "runtime.persona.instance.steering", workspace_id=WORKSPACE)["steering"] for p in row["parents"]]
    assert parents(MEMBER) == parents(None) == [world["team"]] and parents(STRANGER) == []


def test_a_switch_names_whom_it_holds_for(world):
    """Every agent on the persona's profile, another persona's too: the ones the asker may not see are only a number."""

    from agent_runtime.agents import PersonaInstanceStore

    other = add_instance(PersonaInstanceStore(), persona_id="qa", placement_id="qa_agent_1", display_name="Other",
                         workspace_id=WORKSPACE).id
    here, team = {world["local"], world["loose"], other}, {world["team"], "personainst_teamalias"}
    for persona_id in ("dev", "qa"):
        told = {account: result(account, "runtime.persona.toolset.list", persona_id=persona_id)
                for account in (None, MEMBER, STRANGER)}
        assert {account: (set(answer["shared_with"]), answer["agents_unseen"]) for account, answer in told.items()} == {
            None: (here | team, 0), MEMBER: (here | team, 0), STRANGER: (here, 2)}


def test_a_workspace_row_names_its_own_agents(world):
    """For Eternia's workspace cards: each row names who is placed in it, nobody else's row does, and an account that may
    not read a workspace gets neither its row nor a name out of it."""
    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    nameless = add_instance(store, persona_id="dev", placement_id="local_agent_2", display_name="b", workspace_id=WORKSPACE)
    nameless.display_name = ""
    store.write(nameless)
    names = lambda account: {row["id"]: row["agent_names"] for row in result(account, "runtime.workspace.list")["workspaces"]
                             if row["agents"]}
    assert names(MEMBER) == names(None) == {TEAM: ["Team", "Team alias"], WORKSPACE: ["dev", "Local"]}
    assert names(STRANGER) == {WORKSPACE: ["dev", "Local"]}


def test_an_unchecked_membership_is_unavailable_never_denied(world):
    world["backend"]["up"] = False
    listing = result(MEMBER, "runtime.workspace.list")
    assert listing["complete"] is False and TEAM not in json.dumps(listing["workspaces"])
    for method, params in (("runtime.workspace.get", {"workspace_id": TEAM}),
                           ("runtime.persona.instance.steering", {"workspace_id": TEAM}),
                           ("runtime.provider.list", {"persona_instance_id": world["team"]}),
                           ("runtime.operator.conversation.skills", _agents_skills(world["team"]))):
        assert call(MEMBER, method, **params)["error"]["data"]["reason"] == "membership_unavailable", method
    assert result(MEMBER, "runtime.persona.list")["complete"] is False
    assert result(None, "runtime.workspace.get", workspace_id=TEAM)["workspace"]["id"] == TEAM


def test_the_discussions_list_answers_what_it_can_and_says_when_that_is_not_all(world, caplog):
    """For Eternia's chat list: one workspace nobody can check or read never takes the others off it."""
    from agent_runtime.discussions import NativeContext
    from agent_runtime.install_roots import roots
    from agent_runtime.store.workspaces import workspace_path
    from hermes_constants import get_hermes_home

    service = SimpleNamespace(context=NativeContext(roots.store_root(), get_hermes_home(), "install"))

    def listed(account):
        frame = serve_rpc.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "runtime.discussion.workspaces", "params": {}},
            dataclasses.replace(_context(account), discussions=lambda: service))
        assert not any(secret in json.dumps(frame) for secret in (world["realm"], *([TEAM] if account == STRANGER else ())))
        return {row["id"] for row in frame["result"]["workspaces"]}, frame["result"]["complete"]

    assert listed(MEMBER) == ({WORKSPACE, TEAM}, True)
    assert listed(STRANGER) == ({WORKSPACE}, True)
    world["backend"]["up"] = False
    # MUTATION (``access.account_workspace_list``): answer True and the unreachable team is a whole list.
    assert listed(MEMBER) == ({WORKSPACE}, False)
    assert listed(STRANGER) == ({WORKSPACE}, True)
    world["backend"]["up"] = True
    workspace_path(WORKSPACE).write_text("{broken", encoding="utf-8")
    # MUTATION (``store.base._list_models``): raise whatever *unreadable* is and one damaged record empties the list.
    assert listed(MEMBER) == ({TEAM}, False)
    assert WORKSPACE in caplog.text
    workspace_path(TEAM).write_text("{broken", encoding="utf-8")
    assert listed(MEMBER) == listed(STRANGER) == (set(), False)


@pytest.mark.parametrize("bad", ["{broken", "null"])
def test_a_broken_record_leaves_the_others_listed_and_only_the_operator_reads_which(world, bad):
    """For Eternia's lists: one workspace or realm file that cannot be read costs its own row, no other; the list says
    it is not whole, nothing is called missing, and nobody but this computer's operator learns which one it is."""
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.store.locations import realm_path, workspace_path

    def rows(account, kind):
        answer = result(account, f"runtime.{kind}.list")
        return {row["id"] for row in answer[f"{kind}s"]}, answer.get("complete"), answer.get("unreadable")

    agents = lambda account: json.dumps(result(account, "runtime.persona.instance.list"))
    store = RealmStore()
    other = store.create(name="Other")
    store.set_default_pointer(world["realm"])
    broken = WorkspaceStore().create(name="Broken", realm_id=other.id)
    placed = _seed_row("personainst_placed", persona_id="dev", display_name="Placed")
    placed.workspace_id = broken.id
    from agent_runtime.agents import PersonaInstanceStore
    PersonaInstanceStore().update(placed)
    whole = {account: rows(account, "workspace") for account in (None, MEMBER, STRANGER)}
    path = workspace_path(broken.id)
    good = path.read_bytes()
    path.write_text(bad, encoding="utf-8")

    for account, (ids, *_rest) in whole.items():
        assert rows(account, "workspace") == (ids - {broken.id}, False, None if account else [broken.id])
        if account:
            assert broken.id not in agents(account) and "personainst_placed" not in agents(account)
            assert broken.id not in json.dumps(result(account, "runtime.workspace.list"))
    assert "personainst_placed" in agents(None)  # its agent is this computer's still
    scoped = result(None, "runtime.persona.instance.list", realm_id=other.id)
    assert scoped["persona_instances"] == [] and scoped["hidden"]["complete"] is False
    # Not a missing workspace, and its realm is not an empty one.
    assert call(None, "runtime.workspace.get", workspace_id=broken.id)["error"]["data"]["reason"] != "not_found"
    assert result(None, "runtime.workspace.get", workspace_id=TEAM)["workspace"]["id"] == TEAM
    realm = next(row for row in result(None, "runtime.realm.list")["realms"] if row["id"] == other.id)
    assert realm["actions"]["archive"] == {"allowed": False, "reason": "workspace_unreadable"}
    # Nothing here touched the file: whole again, it is simply back.
    assert path.read_text(encoding="utf-8") == bad
    path.write_bytes(good)
    assert {account: rows(account, "workspace") for account in whole} == whole

    realms, team = rows(None, "realm")[0], realm_path(world["realm"])
    store.set_active(other.id)
    team.write_text(bad, encoding="utf-8")
    assert rows(None, "realm") == (realms - {world["realm"]}, False, [world["realm"]])
    assert result(None, "runtime.realm.list")["default_realm_id"] is None
    assert rows(None, "workspace") == (whole[None][0], False, None)
    for account in (MEMBER, STRANGER):
        assert rows(account, "realm")[1:] == (False, None) and TEAM not in rows(account, "workspace")[0]
        assert world["realm"] not in json.dumps(result(account, "runtime.realm.list"))
    for method in ("runtime.workspace.list", "runtime.persona.instance.list"):
        assert call(None, method, realm_id=world["realm"])["error"]["data"]["reason"] != "not_found"
    assert team.read_text(encoding="utf-8") == bad


#: Each console-tier call that only tells of what it names, and what of the team it is asked about.
CONSOLE_READS = {
    **dict.fromkeys(("runtime.level.get", "runtime.workspace.artifacts.list", "runtime.workspace.recipe.script",
                     "runtime.workspace.recipe.show", "runtime.workspace.slots.show"), {"workspace_id": TEAM}),
    "runtime.persona.instance.slots.show": {"persona_instance_id": "team"},
    **dict.fromkeys(("runtime.realm.agents.show", "runtime.realm.sync.changes", "runtime.realm.sync.history",
                      "runtime.realm.sync.status"),
                    {"realm_id": "realm"}),
}


def test_a_console_read_tells_a_stranger_nothing(world):
    assert set(CONSOLE_READS) == {name for name in method_names() if getattr(serve_rpc._METHODS[name], "reads", ())}

    def reason(account, method):
        named = {key: world.get(value, value) for key, value in CONSOLE_READS[method].items()}
        return call(account, method, **named).get("error", {}).get("data", {}).get("reason")

    ours = ("not_found", "membership_unavailable")
    for method in CONSOLE_READS:
        assert reason(STRANGER, method) == ("instance_not_found" if "instance" in method else "not_found"), method
        assert reason(MEMBER, method) not in ours and reason(None, method) not in ours, method
    assert result(STRANGER, "runtime.level.get", workspace_id=WORKSPACE)["present"] is False  # any account's to read
    world["backend"]["up"] = False
    assert {reason(MEMBER, method) for method in CONSOLE_READS} == {"membership_unavailable"}


def test_a_paired_account_works_on_no_board_of_a_team_it_is_not_in(world):
    from agent_runtime.work import Reason
    from agent_runtime.work.boards.model import WorkScope

    install, observe = _install(), {"observe": True}

    def ask(account, method, **params):
        built = []
        context = dataclasses.replace(_context(account), spawn_reply=lambda build: built.append(build) or True)
        frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)
        return built[0]() if built else frame

    def owners(account, method="runtime.work.capabilities", **params):
        return {row["workspace_id"] for row in ask(account, method, **params, **observe)["result"]["owners"]}

    def reason(account, method, workspace=TEAM):
        board = {"install_id": install, "owner": WorkScope(install, workspace).owner}
        return ask(account, method, **board).get("error", {}).get("data", {}).get("reason")

    assert TEAM in owners(None) & owners(MEMBER) and WORKSPACE in owners(STRANGER) and TEAM not in owners(STRANGER)
    tasks_of_the_persona = {"install_id": install, "kind": "agent", "assignee": "persona:dev"}
    assert TEAM in owners(MEMBER, "runtime.work.list", **tasks_of_the_persona)
    assert TEAM not in owners(STRANGER, "runtime.work.list", **tasks_of_the_persona)
    for method in ("runtime.work.list", "runtime.work.start", "runtime.batch.status"):
        assert reason(STRANGER, method) == "work_owner_changed", method
        assert "work_owner_changed" not in (reason(MEMBER, method), reason(STRANGER, method, WORKSPACE)), method
    world["backend"]["up"] = False
    assert reason(MEMBER, "runtime.work.list") == Reason.UNAVAILABLE.value


def test_the_operator_is_told_a_missing_workspace_is_missing(world):
    assert call(None, "runtime.persona.instance.steering", workspace_id=GHOST)["error"]["data"]["reason"] == "not_found"


def test_a_device_cannot_name_another_accounts_scope(world):
    refused = call(STRANGER, "runtime.workspace.get", workspace_id=TEAM, client_scope=MEMBER)
    assert "error" in refused and TEAM not in json.dumps(refused.get("result"))


def test_a_stranger_hears_no_notice_of_another_accounts_workspace(world):
    from agent_runtime.serve.socket.list_changes import ListKind, publish_list_change

    heard = {MEMBER: [], STRANGER: []}
    for account, sink in heard.items():
        assert "result" in call(account, "runtime.lists.subscribe", emit=sink.append)
    try:
        publish_list_change(ListKind.WORKSPACES, {"workspace_id": TEAM, "realm_id": world["realm"],
                                                  "change": "workspace.updated"})
        publish_list_change(ListKind.AGENTS, {"persona_instance_id": world["team"], "workspace_ids": [TEAM]})
        publish_list_change(ListKind.WORKSPACES, {"workspace_id": WORKSPACE, "change": "workspace.updated"})
        # An agent placed in no workspace is every paired account's, so every one hears it.
        publish_list_change(ListKind.AGENTS, {"persona_instance_id": world["loose"], "workspace_ids": []})
        # A task board's news goes where the board is read: the personal one is this computer's account's alone.
        for workspace_id in (TEAM, "personal"):
            publish_list_change(ListKind.BOARDS, {"workspace_id": workspace_id, "change": "rows"})
        all_told()
    finally:
        for account in heard:
            call(account, "runtime.lists.subscribe", watch=False)
    kinds = lambda account: [(f["params"]["kind"], f["params"].get("workspace_id")) for f in heard[account]]
    assert kinds(MEMBER) == [("workspaces", TEAM), ("agents", None), ("workspaces", WORKSPACE), ("agents", None),
                             ("boards", TEAM)]
    assert kinds(STRANGER) == [("workspaces", WORKSPACE), ("agents", None)]


@pytest.mark.parametrize("backend_up, hears", [(True, [MEMBER]), (False, [])])
def test_only_its_readers_hear_a_realm_archived(world, backend_up, hears):
    """A member hears it, a stranger never, and nobody whose membership could not be checked; the read stays refused.
    Mutation: ``return True`` for an archived realm -> the stranger hears it, red."""

    from agent_runtime.serve.socket.list_changes import ListKind, publish_list_change
    from agent_runtime.store import RealmStore

    RealmStore().archive(world["realm"])
    world["backend"]["up"] = backend_up
    heard = {MEMBER: [], STRANGER: []}
    for account, sink in heard.items():
        assert "result" in call(account, "runtime.lists.subscribe", emit=sink.append)
    try:
        publish_list_change(ListKind.REALMS, {"realm_id": world["realm"], "change": "realm.archived"})
        publish_list_change(ListKind.REALMS, {"realm_id": world["realm"], "change": "realm.updated"})
        all_told()
    finally:
        for account in heard:
            call(account, "runtime.lists.subscribe", watch=False)
    assert {account: [f["params"]["change"] for f in frames] for account, frames in heard.items()} == {
        account: ["realm.archived"] if account in hears else [] for account in heard}
    assert "error" in call(MEMBER, "runtime.realm.get", realm_id=world["realm"])


def test_a_stranger_cannot_watch_another_accounts_office(world):
    """KILLING MUTATION (seen red): ``_office_watch`` not asking ``_office_refused`` -> the stranger hears the push."""

    from agent_runtime.serve import publish_office_change, release_all

    heard = {MEMBER: [], STRANGER: []}
    answers = {account: call(account, "runtime.office.subscribe", emit=sink.append, workspace_id=TEAM)
               for account, sink in heard.items()}
    try:
        publish_office_change(TEAM)
        all_told()
    finally:
        for account in heard:
            release_all(account)
    assert "result" in answers[MEMBER] and "error" in answers[STRANGER]
    assert [len(frames) for frames in heard.values()] == [1, 0]


def test_a_stranger_cannot_watch_another_accounts_agents(world):
    from agent_runtime.serve.socket.serve_workspace_subscriptions import PERSONA_INSTANCE_SUBSCRIPTIONS

    heard = {MEMBER: [], STRANGER: []}
    refused = call(STRANGER, "runtime.persona.instance.subscribe", emit=heard[STRANGER].append, workspace_id=TEAM)
    assert refused["error"]["data"]["reason"] == "not_found"
    assert not PERSONA_INSTANCE_SUBSCRIPTIONS.watches(STRANGER, TEAM)
    assert result(MEMBER, "runtime.persona.instance.subscribe", emit=heard[MEMBER].append, workspace_id=TEAM)
    PERSONA_INSTANCE_SUBSCRIPTIONS.unwatch(MEMBER, TEAM)


def test_every_read_says_whose_facts_it_answers():
    from agent_runtime.serve_methods import LOCAL_CONSOLE_METHODS
    from agent_runtime.rpc_methods.account_fence import READ_ACCOUNTS, Answers
    from agent_runtime.serve_methods.serve_rpc.dispatch import _hears_client_scope
    from agent_runtime.vocabulary import TIER_READ

    reads = {name for name, tier in {name: method_tier(name) for name in method_names()}.items() if tier == TIER_READ}
    # MUTATION: drop a declaration and this test names the read nobody decided.
    assert reads == set(READ_ACCOUNTS)
    for name, (answers, evidence) in READ_ACCOUNTS.items():
        assert evidence, name
        if answers is Answers.WORKSPACE:
            assert _hears_client_scope(name), f"{name} never hears a paired device's account"
        if answers is Answers.LOCAL:
            assert name in LOCAL_CONSOLE_METHODS, name


def test_a_discussion_is_set_up_while_another_workspace_cannot_be_checked_and_takes_no_agent_from_it(world, monkeypatch):
    """For Eternia's agent list, a new discussion and an invitation: the good workspace goes on; an agent of the one
    nobody could check is not listed, and naming it says "cannot be checked", never "not yours" and never yes."""
    from agent_runtime.devices import own_account
    from agent_runtime.discussions import DiscussionService, NativeContext
    from agent_runtime.install_roots import roots
    from agent_runtime.store.locations import realm_path, workspace_path
    from hermes_constants import get_hermes_home
    from tests.agent_runtime.test_discussion_runtime import RoomAuthority, room_timings, wait_until

    # Neither is this computer's own account, so the room itself asks about an invited agent.
    monkeypatch.setattr(own_account, "_introduced", lambda: [SimpleNamespace(client_scope="c" * 64)])
    context = NativeContext(roots.store_root(), get_hermes_home(), "install")
    context.member_home = lambda member: context.home  # these agents have no profile of their own
    service = DiscussionService(context, authority=RoomAuthority(SimpleNamespace(lose_callback=False)), **room_timings())
    keys = iter(range(1000))
    local, loose, team, alias = (world[name] for name in ("local", "loose", "team", "alias"))
    here = {local, loose}

    def ask(account, operation, workspace=WORKSPACE, **params):
        frame = serve_rpc.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "runtime.discussion." + operation,
             "params": {"workspace_id": workspace, **params}},
            dataclasses.replace(_context(account), discussions=lambda: service))
        assert not any(name in json.dumps(frame) for name in (TEAM, world["realm"]))
        return frame.get("result"), (frame.get("error") or {}).get("data", {}).get("reason")

    def offered(account, **params):
        answer, reason = ask(account, "roster", purpose="room", **params)
        return reason or ({row["instance_id"] for row in answer["agents"]}, answer["complete"])

    def member(agent):
        return {"install_id": "install", "instance_id": agent}

    def begin(account, *agents, workspace=WORKSPACE):
        settings = {"rounds": 1, "moderator": None, "user_participates": True, "allow_invitations": True}
        answer, reason = ask(account, "run.start_room", workspace, topic="", idempotency_key=f"key-{next(keys)}",
                             spec={"name": "Review", "participants": [*map(member, agents)], "settings": settings})
        return reason or answer["run"]["run_id"]

    def invited(account, agent):
        """Why the open room refused it, and who is in the room then."""
        run_id = begin(account, local, loose)
        wait_until(lambda: service.runs.get(run_id)["phase"] == "open")
        reason = ask(account, "run.invite", run_id=run_id, participant=member(agent), idempotency_key="invite",
                     expect_revision=service.runs.get(run_id)["revision"])[1]
        return reason, {row["instance_id"] for row in service.runs.members(run_id)}

    def told(account, *, complete, agent, itself):
        """The good workspace answers; then the refusal for the team's agent there, and for the team's workspace."""
        assert offered(account) == (here, complete)
        assert begin(account, local, team) == agent
        assert offered(account, workspace=TEAM) == begin(account, local, loose, workspace=TEAM) == itself

    not_yours = {"complete": True, "agent": "scope_denied", "itself": "workspace_not_found"}
    unchecked = {"complete": False, "agent": "membership_unavailable", "itself": "membership_unavailable"}
    service.start()
    try:
        assert offered(MEMBER) == (here | {team, alias}, True)
        told(STRANGER, **not_yours)
        assert invited(STRANGER, team) == ("scope_denied", here)

        world["backend"]["up"] = False
        # MUTATION (``access.account_workspace_list``): leave the unknown out of the third and it reads "not yours".
        told(MEMBER, **unchecked)
        # MUTATION (``native_context.not_listed``): answer ``None`` and the unchecked team's agent is in the room.
        assert invited(MEMBER, team) == ("membership_unavailable", here)
        told(STRANGER, **not_yours)  # as always: the outage is not theirs to hear of
        world["backend"]["up"] = True

        for path in (workspace_path(TEAM), realm_path(world["realm"])):
            good = path.read_bytes()
            path.write_text("{broken", encoding="utf-8")
            told(MEMBER, **unchecked)
            told(STRANGER, **unchecked)
            path.write_bytes(good)
        assert offered(MEMBER) == (here | {team, alias}, True)
    finally:
        service.close()
