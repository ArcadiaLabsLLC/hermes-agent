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
    # No shell verb and no agent's tool says it: the call has no twin on the argv lane.
    from agent_runtime.serve_methods import PEER_METHOD_ALLOWLIST
    from tools.registry import registry
    import tools.schemas  # noqa: F401 - importing fills the registry

    assert SET not in PEER_METHOD_ALLOWLIST and not [n for n in registry.get_all_tool_names() if "rights" in n]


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
