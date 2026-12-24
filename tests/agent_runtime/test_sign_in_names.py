"""What a sign-in is called in each answer: its own name to this machine's owner, a neutral one to every other caller."""

from __future__ import annotations

import base64
import json

import pytest

from agent_runtime.vocabulary import LOCAL_CONSOLE
from tests.agent_runtime.placed_agent import chat_head, placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.agent_runtime.test_chat_billed_lane import _row
from tests.agent_runtime.test_operator_session_inspection import inspect, target
from tests.agent_runtime.test_operator_session_models import catalog  # noqa: F401
from tests.agent_runtime.test_paired_account_writes import _paired

EMAIL, USERNAME, KEY_EMAIL = "ada@example.test", "ada_lovelace", "backup of ada@example.test"
NAMES = ["Sign-in 1", "Sign-in 2", "Work key", "Key 2"]


def _token(claims):
    return ".".join(base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=")
                    for part in ({"alg": "none"}, claims, {"s": 1}))


@pytest.fixture
def sign_ins(monkeypatch):
    """Two sign-ins, one named by its email and one by a username, a key a person named and one named by an email."""
    from hermes_constants import get_hermes_home

    rows = [{**_row(0, _token({"email": EMAIL})), "label": EMAIL, "auth_type": "oauth"},
            {**_row(1, _token({"preferred_username": USERNAME})), "label": USERNAME, "auth_type": "oauth"},
            {**_row(2, "tok-c-123456"), "label": "Work key"}, {**_row(3, "tok-d-123456"), "label": KEY_EMAIL}]
    (get_hermes_home() / "auth.json").write_text(json.dumps({"version": 1, "credential_pool": {"deepseek": rows}}))


def _caller(who):
    """This machine's owner, a device paired to the account whose chat it is, or one of another account."""
    return LOCAL_CONSOLE if who == "owner" else _paired({"own_device": "a", "another_accounts": "b"}[who] * 64).caller


def _call(method, params, caller):
    from agent_runtime.serve_methods import RpcContext, serve_rpc

    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                    context=RpcContext(caller=caller))


def _no_name(frame):
    return not any(name in json.dumps(frame) for name in (EMAIL, USERNAME))


@pytest.mark.parametrize("who", ["owner", "own_device", "another_accounts"])
def test_a_paired_device_reads_a_neutral_name_for_a_sign_in(sign_ins, who):
    """MUTATIONS: ``outward`` always False in ``_runtime_provider_list`` (both devices red), always True (owner red)."""
    frame = _call("runtime.provider.list", {}, _caller(who))
    assert "result" in frame, frame
    (row,) = [row for row in frame["result"]["providers"] if row["id"] == "deepseek"]
    labels = [credential["label"] for credential in row["credentials"]]
    assert labels == ([EMAIL, USERNAME, "Work key", KEY_EMAIL] if who == "owner" else NAMES)
    assert [credential["id"] for credential in row["credentials"]] == ["e0", "e1", "e2", "e3"]
    assert who == "owner" or _no_name(frame)


@pytest.mark.parametrize(("who", "method"), [
    ("owner", "models"), ("own_device", "models"), ("own_device", "model.select")])
def test_a_paired_device_picks_a_model_beside_neutral_names(placed_agent, catalog, sign_ins, who, method):  # noqa: F811
    """The model picker's accounts, read and after a pick. MUTATION: ``_model_reply`` answering everyone alike."""
    pick = {"model_id": '["deepseek","deepseek-flash"]', "scope": "conversation"} if method == "model.select" else {}
    frame = inspect(method, {**target(placed_agent["persona_instance_id"]), **pick}, _caller(who))
    assert "result" in frame, frame
    labels = [row["label"] for row in frame["result"]["facts"]["provider_usage"]["deepseek"]["accounts"]]
    assert labels == ([EMAIL, USERNAME, "Work key", KEY_EMAIL] if who == "owner" else NAMES)
    assert who == "owner" or _no_name(frame)


@pytest.mark.parametrize(("method", "command"), [
    ("runtime.provider.refresh", "auth_refresh_command"), ("runtime.provider.signout", "auth_logout_command")])
def test_a_refusal_names_a_sign_in_neutrally(sign_ins, monkeypatch, method, command):
    """MUTATIONS: ``_exit_text`` answering upstream's words as they are; ``outward`` True for the owner too."""
    from hermes_cli import auth_commands

    def refuse(_args):
        raise SystemExit(f"deepseek credential #2 ({USERNAME}) is not a refreshable OAuth credential.")

    monkeypatch.setattr(auth_commands, command, refuse)
    for who, name in (("owner", USERNAME), ("own_device", "Sign-in 2")):
        told = _call(method, {"provider": "deepseek"}, _caller(who))["error"]["data"]["detail"]
        assert told == f"deepseek credential #2 ({name}) is not a refreshable OAuth credential."
