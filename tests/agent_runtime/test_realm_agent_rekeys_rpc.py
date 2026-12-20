"""Scope A through an authenticated TLS device, the registered dispatcher and durable realm lifecycle.

Only the backend grant response is substituted. Team git, pairing, leave, adoption, pull, chats and the
serve restart use their production doors. Killing mutations and observed reds are in the change commit.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager

import pytest

from tests.agent_runtime.realm_reviews import reviewed
from agent_runtime.agents import PersonaInstanceStore, persona_instance_aliases_path
from agent_runtime.chat_turn import WORKDIR_LOCK
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.devices.hello_address import hello_fields
from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code
from agent_runtime.install_roots import roots
from agent_runtime.realm_sync import publish_realm_sync
from agent_runtime.realm_kit import read_rekey_journal
from agent_runtime.realm_kit import realm_membership
from agent_runtime.realm_kit.rekey_journal import rekey_journal_path
from agent_runtime.store import WorkspaceStore
from tests.agent_runtime.test_realm_rejoin_fresh import CREDENTIAL
from tests.agent_runtime.test_realm_rekey_census import HELPER, LEAD, _seat_two_agents
from tests.agent_runtime.test_serve_gateway_lane import (
    _rpc as gateway_rpc, device_client, gateway_on, loopback_client, running_serve,
)
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team

pytestmark = pytest.mark.usefixtures("serve_liveness_bound")

METHOD = "runtime.realm.agent_rekeys.resolve"
SOURCE = "realm_team"
WORKSPACE = "ws_shared"
SCOPE = "d" * 64
OTHER = "e" * 64
ALIAS = "personainst_qa_agent_9"


def _pair(scope=SCOPE):
    root = roots.store_root()
    ensure_install_identity(root)
    code = mint_pairing_code(root, name="phone", client_scope=scope)
    return redeem_pairing_code(root, code.code, **hello_fields())


@contextmanager
def _remote(credential):
    with running_serve() as handle, device_client(handle, credential) as (connection, hello):
        assert hello["event"] == "hello_ok", hello
        # Probe the registered handler too. An advertised but missing method is not a valid contract.
        assert _rpc(connection, METHOD, {})["error"]["code"] == -32602
        rpc = hello["rpc"]
        assert METHOD in rpc["methods"] and rpc["tiers"][METHOD] == "read"
        assert rpc["params"][METHOD] == ["realm_id", "persona_instance_ids", "client_scope"]
        assert rpc["revision"] >= 7
        yield connection, handle


def _grant(monkeypatch, clone):
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])
    grant = {"id": SOURCE, "server_id": "srv_team", "name": "Team", "slug": "team",
             "git_url": str(clone), "default_workspace_id": WORKSPACE, "default_workspace_name": "Shared"}
    # The grants list, and the membership route the workspace access rule asks (a member: ``pull`` and ``publish``).
    monkeypatch.setattr(realm_membership, "_request_json", lambda method, url, **k: (
        (200, {"allowed": True}) if url.endswith(("=pull", "=publish")) else (200, {"items": [grant]})))


def _member(monkeypatch, tmp_path, scope=SCOPE):
    """The phone's account holds Eternia's brokered sync credential for the team realm, so the workspace access
    rule can prove its membership (``workspaces.AccessCheck``), as a signed-in member's Eternia does."""

    credential = tmp_path / "member.json"
    credential.write_text(json.dumps(dict(client_scope=scope, realm_id=SOURCE, api_base="https://example.invalid",
        api_token="test", git_authorization="test", git_url="https://example.invalid/test",
        expires_at="2099-01-01T00:00:00Z", schema_version=1)), encoding="utf-8")
    monkeypatch.setenv(realm_membership.CREDENTIAL_ENV_VAR, str(credential))


def _rpc(connection, method, params):
    def read(name, **fields):
        return gateway_rpc(connection, "runtime.realm." + name, fields)

    return gateway_rpc(connection, method, reviewed(method, params, read))


def _adopt(connection):
    reply = _rpc(connection, "runtime.realm.adopt", {"credential": CREDENTIAL})
    assert "result" in reply, reply


def _place(connection):
    _adopt(connection)
    _seat_two_agents(WORKSPACE, SOURCE)
    return PersonaInstanceStore().get(LEAD).default_chat_session_id


def _leave(connection):
    answer = _rpc(connection, "runtime.realm.revoked", {"realm_id": SOURCE, "reason": "membership_left"})
    assert "result" in answer, answer
    return answer["result"]


def _ask(connection, *ids, **params):
    return _rpc(connection, METHOD, {"realm_id": SOURCE, "persona_instance_ids": list(ids or (LEAD,)), **params})


def _rows(connection, *ids):
    answer = _ask(connection, *ids)
    assert "result" in answer, answer
    return answer["result"]["results"]


def _expected(journal, old=LEAD, requested=LEAD):
    mapping = journal["map"]
    return {"requested_id": requested, "realm_id_was": SOURCE, "realm_id": mapping["realm_new"],
            "persona_instance_id_was": old, "persona_instance_id": mapping["agents"][old],
            "at": journal["done_at"], "status": "rekeyed"}


def _listed(connection):
    return {row["id"]: row for row in _rpc(connection, "runtime.realm.list", {})["result"]["realms"]}


def _hidden(answer):
    assert answer.get("error") == {"code": 4001, "message": "Resource unavailable.",
                                    "data": {"reason": "not_found"}}, answer
    assert "result" not in answer


@pytest.mark.timeout(100)
def test_persisted_leave_restart_rejoin_and_repeat(gateway_on, monkeypatch, tmp_path):
    team = _Team(tmp_path, monkeypatch)
    _grant(monkeypatch, team.clone("alice", "srv_team"))
    _member(monkeypatch, tmp_path)
    phone = _pair()
    with _remote(phone) as (connection, _):
        chat = _place(connection)
        assert _rows(connection) == [{"status": "unchanged", "requested_id": LEAD}]
        assert publish_realm_sync(SOURCE)["changed"]
        # Neither the private account binding nor the journal travels in the team projection.
        for path in (tmp_path / "alice" / "clone-srv_team" / "realms").rglob("*"):
            if path.is_file():
                assert SCOPE.encode() not in path.read_bytes()
        with WORKDIR_LOCK:
            assert _leave(connection)["rekey"] == "owed"
            assert _rows(connection) == [{"status": "pending", "requested_id": LEAD}]
    with _remote(phone) as (connection, handle):
        first = read_rekey_journal(SOURCE)
        assert first["state"] == "done", first["state"]
        assert _rpc(connection, "runtime.persona.instance.resolve",
                    {"persona_instance_ids": [LEAD]})["result"]["canonical"] == {LEAD: LEAD}
        alias_file = persona_instance_aliases_path()
        alias_file.write_text(json.dumps({ALIAS: LEAD}), encoding="utf-8")
        assert _rows(connection, LEAD, ALIAS, HELPER) == [
            _expected(first), _expected(first, requested=ALIAS), _expected(first, HELPER, HELPER)]
        copy = first["map"]["agents"][LEAD]
        assert _rpc(connection, "runtime.persona.instance.resolve",
                    {"persona_instance_ids": [LEAD, ALIAS, copy]})["result"]["canonical"] == {
                        LEAD: LEAD, ALIAS: LEAD, copy: copy}
        detail = _rpc(connection, "runtime.persona.instance.detail", {"instance_id": copy})
        new_chat = detail["result"]["persona_instance"]["default_chat_session_id"]
        assert new_chat == PersonaInstanceStore().get(copy).default_chat_session_id
        assert chat and new_chat and new_chat != chat and copy in new_chat
        local = {"realm_id": first["map"]["realm_new"]}
        assert _rpc(connection, "runtime.realm.get", local)["result"]["realm"]["rekeyed_from"] is None
        with loopback_client(handle) as operator:
            assert _rpc(operator, "runtime.realm.get", local)["result"]["realm"]["rekeyed_from"]["agents"][LEAD] == copy
            # The list carries the same history under the same rule (AccessCheck.rekey_history, row
            # RT-PKG-THE-REALM-LIST-SAYS-WHICH-WORKSPACES-A-REALM-REKEYED): the operator reads it, the phone never.
            assert _listed(operator)[local["realm_id"]]["rekeyed_from"]["agents"][LEAD] == copy
        assert _listed(connection)[local["realm_id"]]["rekeyed_from"] is None
        _adopt(connection)
        assert _rows(connection) == [{"status": "ambiguous", "requested_id": LEAD}]
        assert "result" in _rpc(connection, "runtime.realm.sync.pull", {"realm_id": SOURCE})
        assert _rows(connection, ALIAS) == [{"status": "original_live", "requested_id": ALIAS}]
        assert PersonaInstanceStore().get(LEAD).default_chat_session_id == chat
        assert _rpc(connection, "runtime.realm.get", {"realm_id": SOURCE})["result"]["realm"]["rekeyed_from"] is None
        with loopback_client(handle) as operator:
            server = _rpc(operator, "runtime.realm.get", {"realm_id": SOURCE})["result"]["realm"]
            assert server["rekeyed_from"] is None
        with WORKDIR_LOCK:
            assert _leave(connection)["rekey"] == "owed"
            assert _rows(connection) == [{"status": "pending", "requested_id": LEAD}]
    with _remote(phone) as (connection, _):
        second = read_rekey_journal(SOURCE)
        assert second["map"]["realm_new"] != first["map"]["realm_new"]
        assert _rows(connection) == [_expected(second)]

        # This cycle no longer carries HELPER. Its last applicable transition is filed beside the head.
        del second["map"]["agents"][HELPER]
        _write(second)
        assert _rows(connection, HELPER) == [_expected(first, HELPER, HELPER)]
        second["done_at"] = first["done_at"]
        _write(second)
        assert _rows(connection) == [{"requested_id": LEAD, "status": "ambiguous"}]


def _write(journal):
    rekey_journal_path(SOURCE).write_text(json.dumps(journal), encoding="utf-8")


def test_account_binding_and_bounded_request(gateway_on, monkeypatch, tmp_path):
    _grant(monkeypatch, _Team(tmp_path, monkeypatch).clone("alice", "srv_team"))
    phone = _pair()
    with _remote(phone) as (owner, handle):
        _place(owner)
        with device_client(handle, _pair(OTHER)) as (other, hello):
            assert hello["event"] == "hello_ok"
            _adopt(other)  # refreshing the grant cannot steal the placement
            _hidden(_ask(other))
            assert _ask(other, client_scope=SCOPE)["error"]["data"]["reason"] == "device_account_mismatch"
            assert _leave(owner)["rekey"] == "done"
            journal = read_rekey_journal(SOURCE)
            assert _rows(owner) == [_expected(journal)]
            _hidden(_ask(other))
            _hidden(_ask(other, realm_id="realm_missing"))
            replay = _rpc(other, "runtime.realm.revoked", {"realm_id": SOURCE, "reason": "membership_left"})
            assert "error" in replay and journal["map"]["realm_new"] not in str(replay)
            detail = _rpc(other, "runtime.realm.get", {"realm_id": journal["map"]["realm_new"]})
            assert detail["result"]["realm"]["rekeyed_from"] is None
        _hidden(_ask(owner, LEAD, "personainst_unrelated_1"))
        for params in ({"realm_id": "../other"}, {"realm_id": 7}, {"owner": OTHER},
                       *({"persona_instance_ids": ids} for ids in
                         ([], [LEAD] * 201, ["../other"], [""], [" "], [None], ["x" * 201], LEAD))):
            assert _ask(owner, **params)["error"]["code"] == -32602, params
        assert _rows(owner, *([LEAD] * 200)) == [_expected(journal)] * 200
        workspace = journal["map"]["workspaces"][WORKSPACE]
        WorkspaceStore().archive(workspace)
        _hidden(_ask(owner))
        params = {"realm_id": journal["map"]["realm_new"]}
        for method in ("runtime.realm.archive", "runtime.realm.unarchive"):
            reply = _rpc(owner, method, params)
            assert "result" in reply and reply["result"]["rekeyed_from"] is None, reply
            _hidden(_ask(owner))
        WorkspaceStore().unarchive(workspace)
        assert _rows(owner) == [_expected(journal)]


def test_unattributed_grants_are_operator_only(gateway_on, monkeypatch, tmp_path):
    _grant(monkeypatch, _Team(tmp_path, monkeypatch).clone("alice", "srv_team"))
    with _remote(_pair()) as (remote, handle), loopback_client(handle) as operator:
        _place(operator)
        _adopt(remote)
        _hidden(_ask(remote, client_scope=SCOPE))
        assert _leave(operator)["rekey"] == "done"
        journal = read_rekey_journal(SOURCE)
        assert not journal.get("owner")
        _hidden(_ask(remote))
        assert _rows(operator) == [_expected(journal)]


def test_two_installs_same_ids_and_untrusted_history(gateway_on, monkeypatch, tmp_path):
    team = _Team(tmp_path, monkeypatch)
    copies = []
    for member in ("alice", "bob"):
        team.be(member)
        _grant(monkeypatch, team.clone(member, "srv_team"))
        with _remote(_pair()) as (connection, handle):
            _place(connection)
            assert _leave(connection)["rekey"] == "done"
            journal = read_rekey_journal(SOURCE)
            assert _rows(connection) == [_expected(journal)]
            copies.append(journal)
            if member == "alice":
                continue
            assert copies[0]["map"]["agents"][LEAD] != journal["map"]["agents"][LEAD]
            _write({**journal, "owner": copies[0]["owner"]})
            _hidden(_ask(connection))
            _write({**journal, "state": "running", "done_at": None})
            assert _rows(connection) == [{"requested_id": LEAD, "status": "pending"}]
            _write({**journal, "done_at": "yesterday"})
            _hidden(_ask(connection))
            _write({**journal, "map": {**journal["map"], "realm_old": "realm_unrelated"}})
            _hidden(_ask(connection))
            rekey_journal_path(SOURCE).write_text("{", encoding="utf-8")
            _hidden(_ask(connection))
            with loopback_client(handle) as operator:
                assert _rows(operator) == [{"requested_id": LEAD, "status": "ambiguous"}]
