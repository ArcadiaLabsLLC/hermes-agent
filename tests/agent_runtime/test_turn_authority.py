"""A harness verb from an agent's shell acts as whoever started the turn (row
RT-PKG-A-HARNESS-COMMAND-AN-AGENT-RUNS-FROM-ITS-SHELL-IS-NOT-THE-MACHINE-OWNER)."""

from __future__ import annotations

import pytest

from agent_runtime.chat_turn import TURN_AUTHORITY_ENV, apply_run_context_child_env, turn_authority_scope
from types import SimpleNamespace

from agent_runtime.serve_methods import TurnRequesters, cli_requester_scope
from agent_runtime.vocabulary import CALLER_PEER, LOCAL_CONSOLE, RpcCaller
from hermes_cli.harness_parts.cli_authority import cli_authority
from agent_runtime.serve_process.request_dispatch import RequestDispatch

_PEER = RpcCaller(kind=CALLER_PEER, transport="gateway", peer_install_id="other")


@pytest.fixture
def operator_shell(monkeypatch):
    monkeypatch.delenv(TURN_AUTHORITY_ENV, raising=False)
    monkeypatch.delenv("HERMES_SESSION_ID", raising=False)
    from gateway.session_context import scoped_current_session_id

    with scoped_current_session_id(""):
        yield monkeypatch


def _serve() -> SimpleNamespace:
    """What ``RequestDispatch`` reads of its serve session: that serve's own turn tokens."""
    return SimpleNamespace(turn_requesters=TurnRequesters())


def test_a_turns_shell_carries_its_own_token_only():
    """Mutation: skip the env write in ``apply_run_context_child_env``."""

    env = {TURN_AUTHORITY_ENV: "stale"}
    apply_run_context_child_env(env)
    assert TURN_AUTHORITY_ENV not in env
    requesters = TurnRequesters()
    token = requesters.lend(_PEER, "chat")
    with turn_authority_scope(_PEER, token):
        apply_run_context_child_env(env)
        assert env[TURN_AUTHORITY_ENV] == token and requesters.requester_for_token(token) == _PEER


def test_a_token_from_an_ended_turn_is_refused():
    """Mutation: keep the token past the turn in ``TurnRequesters.drop``."""

    serve = _serve()
    token = serve.turn_requesters.lend(_PEER, "chat")
    assert RequestDispatch._argv_requester(serve, {"turn_authority": token}, None) == _PEER
    serve.turn_requesters.drop(token)
    assert RequestDispatch._argv_requester(serve, {"turn_authority": token}, None) is None


def test_a_token_one_serve_minted_is_refused_by_another_serve_in_the_process():
    """Two serves in one process hold their own turn tokens. Mutation: make ``TurnRequesters._by_token`` one dict
    shared by every instance (a class attribute)."""

    first, second = _serve(), _serve()
    token = first.turn_requesters.lend(_PEER, "chat")
    assert RequestDispatch._argv_requester(first, {"turn_authority": token}, None) == _PEER
    assert RequestDispatch._argv_requester(second, {"turn_authority": token}, None) is None


def test_a_session_token_no_turn_holds_is_refused():
    """A guessed or copied token runs nothing, never as the machine owner. Mutation: fall back to the connection's
    caller in ``_argv_requester``."""

    serve = _serve()
    assert RequestDispatch._argv_requester(serve, {"turn_authority": "guessed"}, None) is None
    assert RequestDispatch._argv_requester(serve, {}, None).kind == "stdio_owner"


def test_a_session_without_a_valid_token_is_refused(operator_shell):
    """Mutation: answer CLI_CONSOLE for a shell with a session and no token in ``cli_authority``."""

    operator_shell.setenv("HERMES_SESSION_ID", "persona_chat_someone_1")
    from gateway.session_context import scoped_current_session_id

    with scoped_current_session_id("persona_chat_someone_1"):
        decision = cli_authority("runtime.agent.retire")
    assert not decision.ok and decision.authority is None


def test_the_operators_own_shell_runs_as_the_machine_owner(operator_shell):
    decision = cli_authority("runtime.agent.retire")
    assert decision.ok and decision.authority.caller.transport == "cli"


def test_a_remote_started_turns_create_and_retire_are_refused():
    """Inside the serve's argv lane a relayed verb mints for the turn's requester. Mutation: mint CLI_CONSOLE in
    ``cli_authority`` regardless of the bound requester."""

    from hermes_cli.harness_parts.persona.lifecycle_commands import _cli_authority

    with cli_requester_scope(_PEER):
        for method in ("runtime.agent.create", "runtime.agent.retire", "runtime.agent.place"):
            authority, denial = _cli_authority(method)
            assert authority is None and denial["data"]["reason"] == "scope_denied", method
    with cli_requester_scope(LOCAL_CONSOLE):
        assert _cli_authority("runtime.agent.retire")[1] is None


def test_an_agents_shell_hands_the_verb_to_the_serve_with_its_token(operator_shell):
    """The relay carries the token and exits with the serve's code; an unreachable serve refuses."""

    from agent_runtime.serve.socket.serve_socket.cli_route import RelayKind, RelayOutcome

    sent = {}

    def relay(argv, **kw):
        sent.update(argv=argv, token=kw.get("turn_authority"))
        return RelayOutcome(RelayKind.SERVED, code=3)

    operator_shell.setenv(TURN_AUTHORITY_ENV, "tok")
    operator_shell.setattr("agent_runtime.serve.socket.serve_socket.cli_route.relay_argv", relay)
    operator_shell.setattr("sys.argv", ["hermes", "harness", "persona", "instance", "retire", "x"])
    with pytest.raises(SystemExit) as exited:
        cli_authority("runtime.agent.retire")
    assert exited.value.code == 3 and sent == {"argv": ["harness", "persona", "instance", "retire", "x"], "token": "tok"}
    operator_shell.setattr("agent_runtime.serve.socket.serve_socket.cli_route.relay_argv",
                           lambda argv, **kw: RelayOutcome(RelayKind.UNREACHED, "no_auth_token"))
    assert not cli_authority("runtime.agent.retire").ok


def test_only_this_machines_own_console_is_lent_a_turn_token_or_a_local_model():
    """A device, a channel, a peer or an unplaced caller is refused, a caller with no connection too, and a device's
    login never reads as the owner's. Mutation: take a method out of ``LOCAL_CONSOLE_METHODS``."""

    from agent_runtime.serve_methods import RpcContext, authorize, handle_request, method_tier
    from agent_runtime.vocabulary import (CALLER_COMPUTER, CALLER_DEVICE, DEVICE_SUBJECT_PROVIDER, UNKNOWN_CALLER)
    from gateway.owner_identity import host_owner_subject, principal_subject

    name, model = "runtime.gateway.turn_token", "runtime.local_llama.lend"
    phone, bot = (RpcCaller(kind=CALLER_DEVICE, transport="gateway", device_id="x", device_tier="console",
                            device_kind=kind) for kind in ("device", "channel"))
    computer = RpcCaller(kind=CALLER_COMPUTER, transport="reverse", computer_id="desk", computer_grant="account")
    for caller in (phone, bot, computer, _PEER, UNKNOWN_CALLER):
        for lent in (name, model, "runtime.gateway.turn_chat"):
            assert not authorize(method_tier(lent), caller, method=lent).ok, (lent, caller)
    request, serve = {"jsonrpc": "2.0", "id": 1, "method": name,
                      "params": {"origin": "local", "session_id": "chat"}}, TurnRequesters()
    assert "error" in handle_request(request, RpcContext(caller=LOCAL_CONSOLE))
    unheld = handle_request({**request, "method": model, "params": {"model_id": "m", "persona_instance_id": "p", "turn_id": "t"}},
                            RpcContext(caller=LOCAL_CONSOLE))
    assert "this caller has none" in unheld["error"]["message"]
    reply = handle_request(request, RpcContext(caller=LOCAL_CONSOLE, lend_turn_token=serve.lend))
    assert serve.requester_for_token(reply["result"]["token"]) == LOCAL_CONSOLE
    login = {"user_id": "account", "provider": DEVICE_SUBJECT_PROVIDER}
    assert principal_subject(login) != host_owner_subject()
