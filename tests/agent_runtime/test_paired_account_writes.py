"""A paired device changes a server realm's workspace, realm or agent only where its account may publish that realm.

Rows RT-PKG-A-WORKSPACE-OR-REALM-CHANGE-FROM-A-PAIRED-DEVICE-ANSWERS-ONLY-WHAT-ITS-ACCOUNT-MAY-CHANGE and
RT-PKG-A-PAIRED-ACCOUNT-CHANGES-NO-LOCAL-AGENTS-MODEL-PROFILE-SKILLS-OR-PERMISSIONS (its server-realm half). Through
the dispatcher, on ``test_read_accounts``' stores: STRANGER is no member; MEMBER may pull, and publish once ``world``
says so.
"""

from __future__ import annotations

import dataclasses

import pytest

from agent_runtime.realm_membership import realm_membership
from agent_runtime.serve import serve_rpc
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - the fixtures
    MEMBER, STRANGER, TEAM, _context, call, dev_persona, qa_persona, result, world)
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE

#: verb -> what a call names of the team realm: its workspace, its realm or its agent.
W, R, A = {"workspace_id": TEAM}, {"realm_id": "<realm>"}, {"persona_instance_id": "<team>"}
WRITES = {
    "runtime.persona.instance.set_model": {**A, "model": "m", "provider": "openrouter"},
    "runtime.persona.instance.update_profile": {**A, "current_chat_goal": "taken"},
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
    "runtime.workspace.assign_realm": {"workspace_id": WORKSPACE, **R},
    "runtime.workspace.move_realm": {"workspace_id": WORKSPACE, **R},
    "runtime.workspace.slots.declare": W,
    "runtime.workspace.category.set": W,
    "runtime.workspace.guidance.set": W,
    "runtime.workspace.chat.share": W,
    "runtime.workspace.skills.add": W,
    "runtime.workspace.skills.remove": W,
    "runtime.office.upsert": W,
    "runtime.office.remove": W,
    "runtime.office.surface.update": W,
    "runtime.office.resolve_conflict": W,
    "runtime.level.set": W,
    "runtime.level.clear": W,
    "runtime.realm.set_default": R,
    "runtime.realm.archive": R,
    "runtime.realm.unarchive": R,
    "runtime.realm.agents.set": R,
    "runtime.realm.skills.share": R,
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
def publishes(monkeypatch):
    monkeypatch.setattr(realm_membership, "_request_json", lambda method, url, **kw: (200, {"allowed": True}))


@pytest.mark.parametrize("method", WRITES)
def test_a_change_needs_the_accounts_publish_right(world, method):  # noqa: F811
    ids = {"<realm>": world["realm"], "<team>": world["team"]}
    params = {key: ids.get(value, value) if isinstance(value, str) else value for key, value in WRITES[method].items()}
    # A member who may only pull reads the realm and changes nothing in it either.
    for account in (STRANGER, MEMBER):
        assert _reason(_send(account, method, params)) == "not_found", account
    world["backend"]["up"] = False
    assert _reason(_send(MEMBER, method, params)) == "membership_unavailable"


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


def test_no_other_spelling_reaches_it(world):  # noqa: F811
    for spelled in (f" {TEAM} ", f".{TEAM}."):
        assert "error" in call(STRANGER, "runtime.office.upsert", workspace_id=spelled, actor={})
        assert _reason(call(STRANGER, "runtime.workspace.rename", workspace_id=spelled, name="taken")) == "not_found"
    assert _reason(call(STRANGER, "runtime.agent.retire", persona_instance_id=world["alias"])) == "not_found"
    # Naming no realm lands a new workspace in the default one.
    result(None, "runtime.realm.set_default", realm_id=world["realm"])
    assert _reason(call(STRANGER, "runtime.workspace.create", name="in", idempotency_key="k")) == "not_found"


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
