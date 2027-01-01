"""What this computer's Eternia says its account may publish decides where the backend cannot be asked.

Owner ruling 2026-12-18 (a member who may only pull runs nothing on a shared realm's agents), kept with no realm
credential, which is how Eternia starts every serve. ``runtime.realm.rights.set`` hands the right over; the one access
rule reads it. The discussion half runs in ``test_discussion_realm_runs``.
"""

from __future__ import annotations

import pytest

from agent_runtime.realm_membership import known_publish_right, realm_membership
from agent_runtime.serve_methods import RpcContext
from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_PEER, RpcCaller
from agent_runtime.workspace_access import Access, AccessCheck, AccessReader, Intent
from tests.agent_runtime.test_paired_account_reads import _ask, _console
from tests.agent_runtime.test_paired_account_writes import (  # noqa: F401 - the fixtures
    _in_namespace, _paired, _rename, account)
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - the fixtures
    MEMBER, STRANGER, TEAM, dev_persona, qa_persona, world)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE

SET = "runtime.realm.rights.set"


def _say(rights, *, scope=MEMBER, context=None):
    return _ask(context or _console(), SET, client_scope=scope, rights=rights)


def _own(intent, workspace=TEAM):
    return AccessCheck(AccessReader(MEMBER, False, True), intent=intent).workspace(workspace)


def test_the_right_eternia_says_decides_a_run_and_a_change(account):  # noqa: F811
    realm, phone = account["realm"], _paired(MEMBER)
    # Nobody has said: a run waits; a change is made, as the bundled runtime makes it.
    assert (_own(Intent.RUN), _own(Intent.WRITE)) == (Access.UNKNOWN, Access.ALLOWED)
    assert "result" in _rename(phone)
    assert _say({realm: True})["result"] == {"known": 1}
    assert (_own(Intent.RUN), _own(Intent.WRITE)) == (Access.ALLOWED, Access.ALLOWED)
    _say({realm: False})
    assert (_own(Intent.RUN), _own(Intent.WRITE), _own(Intent.READ)) == (Access.DENIED, Access.DENIED, Access.ALLOWED)
    assert _rename(phone)["error"]["data"]["reason"] == "not_found"
    # A new answer replaces the last one whole, and a sign-out forgets it.
    _say({"another_realm": True})
    assert _own(Intent.RUN) is Access.UNKNOWN
    _say({realm: False})
    assert _say(None)["result"] == {"known": None}
    assert (_own(Intent.RUN), _own(Intent.WRITE)) == (Access.UNKNOWN, Access.ALLOWED)


def test_a_local_workspace_asks_no_right(account):  # noqa: F811
    _say({account["realm"]: False})
    assert (_own(Intent.RUN, WORKSPACE), _own(Intent.READ, WORKSPACE)) == (Access.ALLOWED, Access.ALLOWED)


def test_a_pull_only_phone_still_takes_the_realms_changes(account):  # noqa: F811
    _say({account["realm"]: False})
    phone = _paired(MEMBER)
    refused = {verb: _ask(phone, verb, realm_id=account["realm"])["error"]["data"].get("reason")
               for verb in ("runtime.realm.sync.pull", "runtime.realm.sync.publish")}
    # Past the fence the pull is refused by its own handler (no review was shown), never as a missing realm.
    assert refused["runtime.realm.sync.publish"] == "not_found" != refused["runtime.realm.sync.pull"]


def test_a_real_answer_from_the_backend_wins(world, monkeypatch):  # noqa: F811
    """MEMBER's credential is on this computer here, so the backend answers for it."""

    _in_namespace(monkeypatch, "acct-0123456789abcdef")
    _say({world["realm"]: True})
    assert _own(Intent.RUN) is _own(Intent.WRITE) is Access.DENIED  # the backend says pull only
    monkeypatch.setattr(realm_membership, "_request_json", lambda method, url, **kw: (200, {"allowed": True}))
    _say({world["realm"]: False})
    assert _own(Intent.RUN) is _own(Intent.WRITE) is Access.ALLOWED


def test_with_the_backend_down_the_last_word_stands(world, monkeypatch):  # noqa: F811
    _in_namespace(monkeypatch, "acct-0123456789abcdef")
    world["backend"]["up"] = False
    assert _own(Intent.RUN) is Access.UNKNOWN
    for right, answer in ((True, Access.ALLOWED), (False, Access.DENIED)):
        _say({world["realm"]: right})
        assert _own(Intent.RUN) is answer


def test_only_this_computers_console_says_it(account):  # noqa: F811
    realm = account["realm"]
    _say({realm: False})
    peer = RpcContext(connection_key="p", caller=RpcCaller(kind=CALLER_PEER, peer_install_id="inst_b"))
    computer = RpcContext(connection_key="c", caller=RpcCaller(kind=CALLER_COMPUTER, computer_id="pc"))
    # MUTATION (``method_tables``): drop the name and the pull-only phone gives itself the right.
    for context in (_paired(MEMBER), _paired(MEMBER, introduced=False), peer, computer):
        assert "error" in _say({realm: True}, context=context)
    assert known_publish_right(MEMBER, realm) is False
    # No shell verb says it: the call has no twin on the argv lane. That no agent's tool does stands in
    # test_no_registered_model_tool_names_a_console_only_act, which fills the tool registry once for both.
    from agent_runtime.serve_methods import PEER_METHOD_ALLOWLIST

    assert SET not in PEER_METHOD_ALLOWLIST


def test_it_holds_for_one_account_in_its_own_namespace(account, monkeypatch):  # noqa: F811
    realm = account["realm"]
    _say({realm: True})
    assert known_publish_right(STRANGER, realm) is None
    assert _say(None, scope=STRANGER)["result"] == {"known": None}  # another account's sign-out forgets nothing here
    assert known_publish_right(MEMBER, realm) is True
    _paired(MEMBER)  # the namespace is MEMBER's: another account says nothing about it
    assert _say({realm: True}, scope=STRANGER)["error"]["data"]["reason"] == "account_mismatch"
    _in_namespace(monkeypatch, "base")
    assert _say({realm: True})["error"]["data"]["reason"] == "account_mismatch"


@pytest.mark.parametrize("params", [
    {}, {"client_scope": MEMBER}, {"client_scope": MEMBER, "rights": {"r": 1}}, {"client_scope": MEMBER, "rights": []},
    {"client_scope": None, "rights": {}}, {"client_scope": MEMBER, "rights": {}, "why": "x"}])
def test_a_malformed_hand_over_keeps_nothing(account, params):  # noqa: F811
    assert _ask(_console(), SET, **params)["error"]["data"]["reason"] == "invalid_params"
    assert known_publish_right(MEMBER, "r") is None


def test_a_host_only_mark_takes_nothing_from_the_own_account(account, monkeypatch):  # noqa: F811
    """The realm's git host is gone, not the member: the right last said still decides."""

    from agent_runtime import realm_kit

    marks = {"host_state": True}
    monkeypatch.setattr(realm_kit, "read_realm_revocation", lambda _realm: marks, raising=False)
    _say({account["realm"]: True})
    assert _own(Intent.RUN) is Access.ALLOWED
    marks["host_state"] = False  # the member lost the realm
    assert _own(Intent.RUN) is _own(Intent.WRITE) is Access.DENIED


def _add(context, key, *, verb="runtime.agent.place", workspace=TEAM, **more):
    return _ask(context, verb, workspace_id=workspace, persona_id="dev", display_name=f"New {key}",
                idempotency_key=f"add-{key}", **more)


def _seats():
    from agent_runtime.agents import PersonaInstanceStore

    return {item.id for item in PersonaInstanceStore().scan_all().instances}


@pytest.mark.parametrize("verb", ["runtime.agent.create", "runtime.agent.place"])
def test_an_add_where_you_may_only_read_is_refused_in_the_same_words_everywhere(account, verb):  # noqa: F811
    """Mutations, each red: drop the sequence's gate (the console adds); drop the device's half (it hears not_found);
    refuse an unsaid right too (the last add)."""
    from agent_runtime.agent_lifecycle import place_agent_seat

    realm, before = account["realm"], _seats()
    _say({realm: False})
    refused = [_add(context, name, verb=verb, client_scope=MEMBER)["error"]
               for context, name in ((_console(), "console"), (_paired(MEMBER), "phone"))]
    assert [error["data"]["reason"] for error in refused] == ["role_insufficient"] * 2
    assert refused[0] == refused[1] and refused[0]["data"]["rolled_back"] is True and _seats() == before
    stranger = _paired(STRANGER, device="other_phone", introduced=False)
    assert _add(stranger, "stranger", verb=verb, client_scope=STRANGER)["error"]["data"]["reason"] == "not_found"
    assert "result" in _add(_console(), "local", verb=verb, workspace=WORKSPACE, client_scope=MEMBER)
    first = place_agent_seat({"persona_id": "dev", "workspace_id": TEAM, "idempotency_key": "first"})
    assert first.refusal is None, "the first message still makes its seat"
    _say(None)
    assert "result" in _add(_console(), "unsaid", verb=verb, client_scope=MEMBER)


def test_what_a_realm_shares_where_you_may_only_read(account):  # noqa: F811
    from agent_runtime.realm_families import LevelStore

    def change(workspace=TEAM, document='{"version": 3}'):
        done = [_ask(_console(), "runtime.level.set", workspace_id=workspace, document=document),
                _ask(_console(), "runtime.level.clear", workspace_id=workspace)]
        return [item["error"]["data"]["reason"] if "error" in item else "done" for item in done]

    _say({account["realm"]: True})
    assert "result" in _ask(_console(), "runtime.level.set", workspace_id=TEAM, document='{"version": 3}')
    _say({account["realm"]: False})
    assert change(document='{"version": 4}') == ["role_insufficient"] * 2
    assert LevelStore().read(TEAM) == b'{"version": 3}'
    assert change(WORKSPACE) == ["done"] * 2, "a workspace of no shared realm asks nobody"
    _say(None)
    assert change() == ["done"] * 2, "nobody has said"

    def edits():
        done = [_rename(_console()), _ask(_console(), "runtime.workspace.create", name="Mine", idempotency_key="mine",
                                          realm_id=account["realm"]),
                _ask(_console(), "runtime.workspace.move_realm", workspace_id=WORKSPACE, realm_id=account["realm"])]
        return [(item.get("error") or {}).get("data", {}).get("reason") for item in done]

    _say({account["realm"]: False})
    assert edits() == ["role_insufficient"] * 3
    _say({account["realm"]: True})
    assert edits() == [None] * 3


def test_how_much_a_realms_agent_may_do_where_you_may_only_read(account):  # noqa: F811
    """This computer's own account, at its console, on its phone and in its terminal, in a chat of its own."""
    from types import SimpleNamespace

    from agent_runtime.realm_membership import ask_who_was_told
    from hermes_cli.harness_parts.persona.inspect_commands import _cmd_persona_permission_set
    from tests.agent_runtime.test_chat_calls_follow_the_agents_workspace import (
        SETS_LEVEL, _all, _as, _chat, _permission, _told)

    chat, elsewhere = _chat(account["team"], owner=MEMBER), _chat(account["local"], owner=MEMBER, workspace=WORKSPACE)
    asking = [(_as(context), {**chat, "client_scope": MEMBER}) for context in (_console(), _paired(MEMBER))]

    def typed(where):
        return _cmd_persona_permission_set(SimpleNamespace(
            persona_id="dev", session_id=where["session_id"], mode="read_only", reason="", expires_at=None, json=True))

    _say({account["realm"]: False})
    # MUTATION: answer None for a caller with no ``agent_reach`` and the console sets it.
    assert [_told(*who, SETS_LEVEL) for who in asking] == [_all("role_insufficient", SETS_LEVEL)] * 2
    assert typed(chat) == 2 and _permission(chat) is None
    assert typed(elsewhere) == 0 and _told(_as(_console()), elsewhere, SETS_LEVEL) == _all(None, SETS_LEVEL)
    _say(None)
    ask_who_was_told(lambda realm: realm == account["realm"])  # the terminal's own process asks the serve
    assert typed(chat) == 2
    ask_who_was_told(None)
    _say({account["realm"]: True})
    assert [_told(*who, SETS_LEVEL) for who in asking] == [_all(None, SETS_LEVEL)] * 2
    assert typed(chat) == 0


def test_an_agents_own_add_is_refused_by_what_the_serve_was_told(account, monkeypatch):  # noqa: F811
    """The tool runs in the session owner's process, which Eternia tells nothing: it asks the serve, stood in here by
    the serve's own handler. Mutations, each red: never ask the serve; take no answer as a refusal."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    from agent_runtime.agent_lifecycle import perform_agent_place
    from agent_runtime.agent_lifecycle import staff_agent_instances
    from agent_runtime.realm_membership import ask_who_was_told
    from agent_runtime.serve import realm_only_read_on_the_serve
    from agent_runtime.serve.socket.serve_socket import cli_route, target
    from tests.serve_authority import authorized_verb

    said = {account["realm"]: False}

    @contextmanager
    def the_serve(method, params, _seconds):
        if said is None:
            raise TimeoutError
        _say(said)
        answer = _ask(_console(), method, **params)
        _say(None)
        yield answer

    ask_who_was_told(realm_only_read_on_the_serve)
    monkeypatch.setattr(cli_route, "_asked", the_serve)
    monkeypatch.setattr(target, "resolve_socket_target", lambda _root: SimpleNamespace(pid=-1))
    monkeypatch.setattr("agent_runtime.agent_lifecycle.staff._spawn_review", lambda _asker: SimpleNamespace(ok=True))
    monkeypatch.setattr("agent_runtime.agent_lifecycle.staff.idle_instances", lambda *_a, **_k: [])

    def add(workspace=TEAM):
        return staff_agent_instances("dev", workspace=workspace, requested_by=account["team"])

    before = _seats()
    _say(said)  # told in this process too: asked in a chat of an account that cannot even read the realm
    elsewhere = staff_agent_instances("dev", workspace=TEAM, requested_by=account["team"], chat_account=STRANGER)
    assert elsewhere["stopped"]["reason"] == "role_insufficient" and _seats() == before
    # The same ask from its terminal. MUTATION: judge it by ``client_scope`` in ``AgentCreate`` and it is seated.
    typed = authorized_verb(perform_agent_place, "runtime.agent.place")(
        {"persona_id": "dev", "workspace_id": TEAM, "idempotency_key": "typed", "client_scope": STRANGER},
        requested_by=account["team"], agents_own=True)
    assert typed.refusal.data["reason"] == "role_insufficient" and _seats() == before
    _say(None)
    stopped = add()["stopped"]
    assert stopped["reason"] == "role_insufficient" and "Tell the person" in stopped["message"] and _seats() == before
    said = {account["realm"]: True}
    assert add()["placed"] == 1
    said = None
    assert add()["placed"] == 1
    phone = _ask(_paired(MEMBER), "runtime.realm.rights.get", realm_id=account["realm"])
    assert "error" in phone, "only this computer's own processes ask it"


def test_a_real_answer_refuses_the_add_and_a_stranger_still_hears_nothing(world, monkeypatch):  # noqa: F811
    """The backend says MEMBER may only pull; STRANGER's own answer is no to both. Mutation: drop ``may_only_read``'s
    read half -> the stranger learns the workspace is there, red."""
    from tests.agent_runtime.test_paired_account_writes import DEVICE_IDENTITY, caller_scope

    monkeypatch.setattr(caller_scope, "device_identity", DEVICE_IDENTITY)
    _in_namespace(monkeypatch, "acct-0123456789abcdef")
    assert _add(_console(), "real", client_scope=MEMBER)["error"]["data"]["reason"] == "role_insufficient"
    stranger = _paired(STRANGER, device="other_phone", introduced=False)
    assert _add(stranger, "stranger", client_scope=STRANGER)["error"]["data"]["reason"] == "not_found"
