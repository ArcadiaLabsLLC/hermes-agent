"""Gateway Stage 7 — ``peer.agent_chat.execute``, the verb that carries a turn.

The subject of this file is one sentence: **who is asking comes off the
connection.** Everything else here is bookkeeping around it.

Stage 6 established that a peer is a caller KIND answered from an explicit
allowlist rather than a tier word, and that the exclusion in canon 06 therefore
holds by construction. Stage 7 widens that allowlist by exactly one name, so the
tests that matter are the ones that would catch the widening being wider than it
looks: a non-peer running the verb, a peer naming somebody else's install, and a
replayed request id crossing between two paired installs.

Two proven installs asking over the real verb, with real turns on a real owner:
``test_paired_requests_on_the_session_owner``. Here: the allowlist, and what the
verb reads of a request.
"""

from __future__ import annotations
from agent_runtime import rpc_methods  # noqa: E402

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_methods import PEER_METHOD_ALLOWLIST, authorize_call
from agent_runtime.vocabulary import CALLER_PEER, TIER_CONSOLE, RpcCaller, STDIO_OWNER
from agent_runtime.turn_requests import PEER_CHAT_EXECUTE_METHOD
from agent_runtime.rpc_methods.chat_send_params import read_peer_chat_execute
from tests.agent_runtime._serve_rpc_manifest import expected_manifest
from agent_runtime.serve_methods.serve_rpc import method_tier

PEER_A = RpcCaller(
    kind=CALLER_PEER, transport="gateway", peer_install_id="install-a", connection_key="k1"
)
BASE = {
    "turn_request_id": "agent-dispatch-dispatch-abc123",
    "target": "dev",
    "message": "run the suite and tell me what reds",
}


# ── the advertisement ────────────────────────────────────────────────────────


def test_the_verb_is_registered_allowlisted_and_declares_console():
    manifest = serve_rpc.manifest()

    assert PEER_CHAT_EXECUTE_METHOD in manifest["methods"]
    assert method_tier(PEER_CHAT_EXECUTE_METHOD) == TIER_CONSOLE
    # A set plus an integer, again: the manifest grew and the contract did not.
    assert manifest["contract"] == 1
    # R-C8 joined params to the shape, additively: a client that ignores
    # the key keeps working, which is the same rule the set and the map already
    # ride under.
    # The top-level key set is the expectation file's, written by its producer
    # (`python -m tests.agent_runtime._serve_rpc_manifest --write`): a new additive
    # key edits that one file, never this line.
    assert set(manifest) == set(expected_manifest())
    assert PEER_CHAT_EXECUTE_METHOD in PEER_METHOD_ALLOWLIST


def test_the_peer_surface_is_exactly_seven_verbs_wide():
    """Widening is meant to be a visible line in a diff. This is the line that
    makes it visible in the SUITE — and it did: Stage P4's ``peer.media.get``
    reddened this file as well as ``test_peer_authorization``'s literal, which
    is TWO independent pins costing the widening a stated reason each. Neither
    is redundant; they assert from opposite ends (the set, and the set as the
    dispatcher's own authorize walk answers it)."""

    assert PEER_METHOD_ALLOWLIST == frozenset(
        {
            "peer.ping",
            PEER_CHAT_EXECUTE_METHOD,
            "peer.media.get",
            # S2c. The only WRITING name on the surface, and what it writes is
            # the caller's own cache row — see ``test_peer_announce.py`` for the
            # three properties that keep it there.
            "peer.announce",
            # S2b's two reads. Narrow the way ``peer.media.get`` is: a roster
            # scoped to one workspace, and one thread the caller was already
            # given the session id for. Neither enumerates.
            "peer.roster.list",
            "peer.thread.read",
            # D1.07. The execute's Stop: it reaches only a turn the caller's
            # own execute started (``test_peer_agent_chat_cancel.py``).
            "peer.agent_chat.cancel",
        }
    )
    registry = serve_rpc.method_names()
    allowed = [
        name
        for name in registry
        if authorize_call(serve_rpc.method_tier(name), PEER_A, method=name).ok
    ]
    assert allowed == sorted(PEER_METHOD_ALLOWLIST)


def test_a_paired_computers_turn_is_declared_console():
    """A chat turn runs an agent with tools, so anything softer would be a door
    around ``console``. What admits a PEER is the allowlist, not this word."""

    assert serve_rpc.method_tier(PEER_CHAT_EXECUTE_METHOD) == TIER_CONSOLE


# ── who is asking ────────────────────────────────────────────────────────────


def test_a_non_peer_caller_is_refused_with_its_own_reason():
    """Not ``scope_denied``: the chokepoint let a console caller through (it
    holds the console tier), and it is the VERB that has no provenance to run
    the turn under."""

    reply = serve_rpc.handle_request(
        {
            "jsonrpc": "2.0",
            "id": "r1",
            "method": PEER_CHAT_EXECUTE_METHOD,
            "params": dict(BASE),
        },
        serve_rpc.RpcContext(caller=STDIO_OWNER),
    )

    assert "result" not in reply
    assert reply["error"]["data"]["reason"] == rpc_methods.peer.PEER_CHAT_NOT_A_PEER_REASON


# ── what a request holds ─────────────────────────────────────────────────────


def _read(**params):
    return read_peer_chat_execute({**BASE, **params}, peer_install_id="install-a")


def test_each_field_of_a_request_is_read_and_the_install_is_the_connections():
    """MUTATION: read ``peer_install_id`` off the params first and the asker names itself, red."""
    from agent_runtime.store import CORRELATION_ID_MAX_LEN

    # An install-qualified token fits the 64-character fence the boundary enforces.
    token = "g-peer-" + "0" * 32 + "-abcdef123456"
    assert len(token) <= CORRELATION_ID_MAX_LEN
    send = _read(title="suite run", session_id="root-9", new_session=True, max_seconds=120.0, correlation_id=token,
                 peer_install_id="install-b")
    assert (send.peer_install_id, send.turn_request_id, send.target, send.message) == (
        "install-a", BASE["turn_request_id"], "dev", BASE["message"])
    assert (send.title, send.session_id, send.new_session, send.max_seconds, send.correlation_id) == (
        "suite run", "root-9", True, 120.0, token)
    assert _read(target="personainst_dev_agent_2").target == "personainst_dev_agent_2"


@pytest.mark.parametrize(
    ("params", "reason"),
    [
        ({"target": "dev", "message": "hi"}, "turn_request_id_required"),
        ({"turn_request_id": "t", "message": "hi"}, "target_required"),
        ({"turn_request_id": "t", "target": "dev"}, "message_required"),
        (
            {"turn_request_id": "t", "target": "dev", "message": "hi", "max_seconds": -1},
            "max_seconds_invalid",
        ),
        (
            {
                "turn_request_id": "t",
                "target": "dev",
                "message": "hi",
                "correlation_id": "not a token!",
            },
            "correlation_id_invalid",
        ),
    ],
)
def test_malformed_params_refuse_out_loud(params, reason):
    from agent_runtime.turn_requests import ChatTurnInvalid

    with pytest.raises(ChatTurnInvalid) as refused:
        read_peer_chat_execute(params, peer_install_id="install-a")
    assert refused.value.reason == reason


def test_a_connection_that_proved_no_install_is_refused_by_the_reader_too():
    """The verb's handler refuses it first; a second door onto this reader must not be the hole."""
    from agent_runtime.turn_requests import ChatTurnInvalid

    with pytest.raises(ChatTurnInvalid) as refused:
        read_peer_chat_execute(BASE, peer_install_id="  ")
    assert refused.value.reason == "peer_install_unknown"
