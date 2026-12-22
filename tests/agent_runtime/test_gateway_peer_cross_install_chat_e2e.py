"""Stage 7's acceptance: two isolated roots, and a chat turn crossing between them.

The sibling of ``test_gateway_peer_two_roots_e2e``, and it reuses that file's
``_Install`` wholesale rather than growing a second harness — same two real
``harness serve`` children, same sandboxed roots, same operator verbs run as
separate CLI invocations, same reason for processes over threads (a runtime root
resolves from a process-global environment, so two serve loops in one
interpreter would answer for whichever booted last).

What is REAL here: two installs that cannot see each other's disk, paired through both halves of the Stage 6 ceremony;
B's agent routed on A by its address, against A's OWN ``peers.json``; ``peer.agent_chat.execute`` dialled A→B over B's
gateway listener, and the turn's own frames read back on the same socket to their exit.

What is not: one machine, every listener on loopback; and no model turn on B, whose roster is empty, so what is proven is
that the request reached B and was answered by B's own state. An agent's reply across the edge is
``test_agent_messages_between_two_computers``'s.
"""

from __future__ import annotations

import json

import pytest

from tests.agent_runtime._serve_fixtures import two_installs  # a fixture
from tests.agent_runtime.test_gateway_peer_two_roots_e2e import (
    E2E_TEST_TIMEOUT_SECONDS,
    _payload_of,
    _REAL_CHILD_SPAWN,
)

#: Suite-speed Stage 4A's class mark: this file boots real serve/gateway CHILD
#: processes. It selects nothing and skips nothing; it lets the runner's tail
#: report name the class and a scheduler start these files first.
pytestmark = pytest.mark.e2e_child


#: Dialled from install A's environment. Routes B's agent address (argv: B's
#: machine id) through the SAME route the tool uses, dials with the SAME `dial_peer` the
#: Stage 6 acceptance uses, and reads the turn's frames with the same rule the
#: supervisor's remote leg reads them by.
_EXECUTE_SOURCE = r"""
import json, sys
from agent_runtime.install_roots import here
from agent_runtime.vocabulary import Kind
from agent_runtime.running_work.dispatch.agent_request_route import route
from agent_runtime.peer_calls import dial_peer
from agent_runtime.devices.gateway_targets import peer_store_root
from agent_runtime.running_work.dispatch.agent_chat_dispatch import SERVE_STDOUT_EVENT, parse_reply_payload

machine, turn_request_id, method = sys.argv[1], sys.argv[2], sys.argv[3]
root = peer_store_root()
address = f"machine:{machine}/namespace:{here().get(Kind.NAMESPACE)}/persona-instance:dev"
resolved = route(address)
if not hasattr(resolved, "install_id"):
    print(json.dumps({"refused": {"reason": resolved.reason, "message": resolved.message}}))
    raise SystemExit(0)

params = {
    "turn_request_id": turn_request_id,
    "target": resolved.target,
    "message": "Stage 7 acceptance: take a turn on your own install.",
    "max_seconds": 60.0,
}
if method != "peer.agent_chat.execute":
    params = {"turn_request_id": turn_request_id, "persona_id": resolved.target,
              "message": params["message"]}

connection, hello = dial_peer(root, resolved.install_id, timeout_seconds=30.0)
ack = None
lines = []
turn_frames = []
exit_code = None
try:
    connection.send({"jsonrpc": "2.0", "id": "x1", "method": method, "params": params})
    while ack is None:
        frame = connection.read_frame()
        if frame is None:
            raise SystemExit("the edge closed before an ack")
        if frame.get("id") == "x1" and ("result" in frame or "error" in frame):
            ack = frame
    result = ack.get("result") or {}
    request_id = result.get("request_id")
    # A replay emits no frames: they went to the connection that asked.
    if request_id and not result.get("idempotent_replay"):
        connection.set_timeout(120.0)
        while True:
            frame = connection.read_frame()
            if frame is None:
                break
            if frame.get("id") != request_id:
                continue
            turn_frames.append(frame)
            if frame.get("event") == SERVE_STDOUT_EVENT:
                lines.append(frame.get("line") or "")
            elif frame.get("event") == "exit":
                exit_code = frame.get("code")
                break
finally:
    connection.close()

print(json.dumps({
    "resolved": {
        "install_id": resolved.install_id,
        "display_name": resolved.display_name,
        "target": resolved.target,
    },
    "hello_install": (hello.get("install") or {}).get("install_id"),
    "ack": ack,
    "exit_code": exit_code,
    "payload": parse_reply_payload("\n".join(lines)),
    "stdout_lines": lines[-40:],
    # Every frame the turn produced, event names included. Carried so a failure
    # here can say WHY the payload is missing rather than only that it is —
    # which is the difference between "the reader collected nothing" and "the
    # turn printed nothing", and is how the `line`-vs-`stdout` defect was found.
    "turn_frames": turn_frames[-40:],
}))
"""

#: Run in A's environment. An agent request sent through ``agent_chat_send`` itself
#: (owner 2026-12-04: every request is sent at once, no wait) to B's agent by its
#: address, from a sending turn's lane: a declared delivery channel and a sender
#: root the drain resolves, answered here as a serve turn binds them. The handle
#: comes back, the real supervisor runs the remote leg on its own thread, and one
#: delivery pass hands the sender's chat B's answer as its own message.
_SEND_SOURCE = r"""
import json, sys, time
import agent_runtime.running_work.dispatch.delivery_turn as delivery_turn
from agent_runtime.running_work.dispatch.relay_policy import parse_delivery_requested_by
from agent_runtime.install_roots import here
from agent_runtime.vocabulary import Kind
from agent_runtime.upstream_doors import declare_async_delivery_channel
from agent_runtime.chat_turn import chat_root_send_queue, chat_root_send_runner
from agent_runtime.store import send_queue_has_entries
from agent_runtime.chat_turn.engine.chat_root_send_runner import QueuedSendRunner, RunnerPolicy
from tools.agent_chat_tool import agent_chat_send

SENDER_ROOT = "persona_chat_personainst_sender_aaaaaaaaaaaa"
SENDER = ("sender", "personainst_sender")
declare_async_delivery_channel()
delivery_turn.sender_persona = lambda root: SENDER if root == SENDER_ROOT else None

address = f"machine:{sys.argv[1]}/namespace:{here().get(Kind.NAMESPACE)}/persona-instance:dev"
handle = json.loads(agent_chat_send(
    target=address, message="Stage 7 acceptance: an agent request.", requested_by_session=SENDER_ROOT,
))
if handle.get("dispatched"):
    give_up = time.monotonic() + 120
    # The far call runs on its own thread and queues the reply on the sender's root when B answers.
    while time.monotonic() < give_up and not send_queue_has_entries(SENDER_ROOT):
        time.sleep(0.05)
delivered = []


def _run_turn(args, request):
    delivered.append({"dispatch_id": parse_delivery_requested_by(args.requested_by).dispatch_id,
                      "message": args.message})
    return 0, {"ok": True}


# One pass of the chat send queue, only the delivery's chat turn stubbed.
chat_root_send_runner.LANE_RETRY_SECONDS = 0.0
runner = QueuedSendRunner(RunnerPolicy(
    root_is_idle=lambda root: True, run_turn=_run_turn,
))
runner.dispatch_once()
while runner.busy_roots():
    time.sleep(0.01)
runner.shutdown(wait=True)
print(json.dumps({
    "handle": handle,
    "delivered": [{"dispatch_id": call["dispatch_id"], "message": call["message"]} for call in delivered],
}, default=str))
"""


def _last_json(output: str) -> dict:
    """The last JSON object in a child's combined output.

    Scanned from the end rather than taken as the last LINE, for the reason
    ``parse_reply_payload`` exists: a cold interpreter in this repo legitimately
    prints other things around the payload — the SQLite WAL advisory lands on
    stderr after it — and a test that assumed the payload was last would fail on
    an unrelated warning.
    """

    for line in reversed(output.strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    raise AssertionError(f"no JSON object in child output:\n{output[-4000:]}")


def _bound_machine(a, b) -> str:
    """B's machine id as the pairing bound it in A's store: the ``machine:`` segment of B's agents' addresses."""

    peers = json.loads((a.root / "gateway" / "peers.json").read_bytes().decode("utf-8"))["peers"]
    return peers[b.ready["install"]["install_id"]]["machine_id"]


@pytest.fixture
def on_the_session_owner(monkeypatch):
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")  # each install's processes start with this environment


@_REAL_CHILD_SPAWN
@pytest.mark.timeout(E2E_TEST_TIMEOUT_SECONDS)
def test_a_chat_turn_crosses_an_operator_approved_install_edge(two_installs):
    """The stage's acceptance, in the order the lane performs it."""

    a, b = two_installs

    # ── 0. Two installs, and they are genuinely two ──────────────────────────
    assert a.ready["install"]["install_id"] != b.ready["install"]["install_id"]
    assert a.ready["gateway"]["outcome"] == "listening", a.ready["gateway"]
    assert b.ready["gateway"]["outcome"] == "listening", b.ready["gateway"]

    # ── 1. The Stage 6 ceremony, both operator halves ────────────────────────
    code, minted, output = a.cli("gateway", "peers", "pair", "--note", "install B")
    assert code == 0, output
    code, joined, output = b.cli(
        "gateway", "peers", "join", _payload_of(minted), "--timeout", "60"
    )
    assert code == 0, output
    assert joined["peer_install_id"] == a.ready["install"]["install_id"]
    b_machine = _bound_machine(a, b)

    # ── 2. A cross-install target resolves on A, against A's own store ───────
    # …and nothing here reached B: the name, the id and the endpoint all come
    # from the row the ceremony wrote.
    _c, a_rows, _o = a.cli("gateway", "peers", "list")
    row = a_rows["items"][0]
    assert row["peer_install_id"] == b.ready["install"]["install_id"]

    # ── 3. peer.agent_chat.execute, A → B, over B's gateway listener ─────────
    code, output = a.python(
        _EXECUTE_SOURCE,
        b_machine,
        "agent-dispatch-dispatch-accept00",
        "peer.agent_chat.execute",
    )
    assert code == 0, output
    answer = _last_json(output)

    # The address routed to the install the ceremony paired, by its machine.
    assert answer["resolved"]["install_id"] == b.ready["install"]["install_id"]
    assert answer["resolved"]["target"] == "dev"
    # A reached B and not itself.
    assert answer["hello_install"] == b.ready["install"]["install_id"]

    # The ack is an ACCEPT — B's dispatcher answers the method lane inline, so
    # it cannot run a turn there — and it names the install B PROVED about A.
    ack = answer["ack"]["result"]
    assert ack["accepted"] is True
    assert ack["peer"] == a.ready["install"]["install_id"]
    assert ack["request_id"].startswith("chat-")
    assert ack["idempotent_replay"] is False

    # …and the turn then ran on B and answered out of B's OWN roster. These two
    # roots are fresh, so `dev` does not exist there — which is the proof: the
    # argv reached B's real mission-chat handler and was answered by B's state.
    assert answer["exit_code"] == 2, answer["stdout_lines"]
    payload = answer["payload"]
    assert payload is not None, json.dumps(answer["turn_frames"])[:2000]
    assert payload["capability_id"] == "mission.chat.message"
    assert payload["ok"] is False
    assert payload["error_kind"] == "unsupported_persona"
    assert payload["error"] == "unknown persona dev"
    assert payload["persona_id"] == "dev"

    # ── 3b. …and the SAME turn_request_id replays rather than running twice ──
    # This is the property R8's retry posture rests on, proven on the real wire
    # rather than against a fake connection: a dial that dies after B accepted
    # the turn is retried with the same key, and B answers out of its receipt.
    code, output = a.python(
        _EXECUTE_SOURCE,
        b_machine,
        "agent-dispatch-dispatch-accept00",
        "peer.agent_chat.execute",
    )
    assert code == 0, output
    replay = _last_json(output)["ack"]["result"]
    assert replay["idempotent_replay"] is True
    assert replay["request_id"] == ack["request_id"]

    # ── 4. The edge is still exactly two verbs wide ──────────────────────────
    code, output = a.python(
        _EXECUTE_SOURCE,
        b_machine,
        "agent-dispatch-dispatch-accept02",
        "runtime.chat.message",
    )
    assert code == 0, output
    refused = _last_json(output)["ack"]
    assert refused["error"]["data"]["reason"] == "scope_denied"
    assert refused["error"]["data"]["caller"] == "peer"

    # ── 5. The credential never appeared in anything either side printed ─────
    verifier = json.loads(
        (a.root / "gateway" / "peers.json").read_bytes().decode("utf-8")
    )["peers"][b.ready["install"]["install_id"]]["secret_verifier"]
    assert verifier not in json.dumps(minted)
    assert verifier not in json.dumps(joined)
    assert verifier not in json.dumps(a_rows)
    assert verifier not in output
    assert verifier not in json.dumps(answer)

    # ── 6. An agent request through the tool: sent at once, B's answer its own message ──
    # Killing mutation: ``Send.remote`` refuses every paired target again -> no handle, nothing delivered, red.
    code, output = a.python(_SEND_SOURCE, b_machine)
    assert code == 0, output
    sent = _last_json(output)
    handle = sent["handle"]
    assert (handle["ok"], handle["dispatched"]) == (True, True), handle
    assert "reply" not in handle
    # B answered out of its own roster, on its own serve: `dev` is not there.
    (delivered,) = sent["delivered"]
    assert delivered["dispatch_id"] == handle["dispatch_id"]
    assert "unknown persona dev" in delivered["message"], delivered
    assert verifier not in output


@_REAL_CHILD_SPAWN
@pytest.mark.timeout(E2E_TEST_TIMEOUT_SECONDS)
def test_a_request_crosses_the_edge_and_nothing_else_does_until_it_is_revoked(on_the_session_owner, two_installs):
    """While chats run on the session owner. B answers out of its own roster (it has no ``dev``), the edge carries no
    console verb, and nothing printed holds its secret. A revocation is one-sided, so this is A's own row being cut:
    the send is refused at resolution, which is what makes it cost no attempt."""

    a, b = two_installs
    a_id, b_id = (install.ready["install"]["install_id"] for install in (a, b))

    _c, minted, _o = a.cli("gateway", "peers", "pair")
    code, _joined, output = b.cli(
        "gateway", "peers", "join", _payload_of(minted), "--timeout", "60"
    )
    assert code == 0, output
    b_machine = _bound_machine(a, b)

    def asked(request_id, method):
        code, output = a.python(_EXECUTE_SOURCE, b_machine, request_id, method)
        assert code == 0, output
        return _last_json(output), output

    answer, told = asked("agent-dispatch-dispatch-accept00", "peer.agent_chat.execute")
    assert answer["resolved"]["install_id"] == answer["hello_install"] == b_id != a_id
    ack, payload = answer["ack"]["result"], answer["payload"]
    assert (ack["accepted"], ack["peer"], ack["idempotent_replay"]) == (True, a_id, False)
    assert (answer["exit_code"], payload["ok"], payload["error_kind"]) == (2, False, "unsupported_persona"), answer
    assert payload["error"] == "unknown persona dev"

    refused, told_too = asked("agent-dispatch-dispatch-accept02", "runtime.persona.chat.rule.set")
    data = refused["ack"]["error"]["data"]
    assert (data["reason"], data["caller"]) == ("scope_denied", "peer")
    verifier = json.loads((a.root / "gateway" / "peers.json").read_bytes().decode("utf-8"))["peers"][b_id]["secret_verifier"]
    assert verifier and verifier not in told + told_too

    code, revoked, output = a.cli("gateway", "peers", "revoke", b_id)
    assert code == 0, output
    assert revoked["revoked"] is True

    answer, _output = asked("agent-dispatch-dispatch-accept03", "peer.ping")
    assert answer["refused"]["reason"] == "peer_revoked"
    # …and B is still up, so this is a verdict about the ROW rather than about
    # reachability — which is the distinction R8 rests on.
    assert b.ready["gateway"]["outcome"] == "listening"
