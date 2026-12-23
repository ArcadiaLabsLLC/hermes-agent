"""Real installs on one machine: the whole pairing, and what crosses the edge between them.

What is REAL here: three ``harness serve`` CHILD PROCESSES, each with its own runtime root and its own gateway listener on
its own port; the operator verbs run as separate CLI invocations against those roots, the way an operator would type them;
a TLS handshake with a pinned fingerprint; a pairing code that crosses between two installs only because the test carries
it, as a human would. Processes and not threads: a runtime root is resolved from the environment, which is process-global,
so two serve loops in one interpreter would answer for whichever booted last.

Not real: **one machine.** Every listener binds loopback, a config VALUE and not different code, but "install A reached
install B across a LAN" stays unproven until somebody runs it on two machines.

The serves boot once, for the file's first test, and every test starts with no edge and no code in any of the three
(``three_installs``): a serve answers from those files and keeps nothing of them, which the pairing test reads too. The
event log and the roster stay, so a test reads the log from where it found it.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import partial
from types import SimpleNamespace

import pytest

from tests.agent_runtime._serve_fixtures import _Install, boot_together, stop_together
from tests.agent_runtime.serve_hellos import pair_hello

#: Suite-speed Stage 4A's class mark: this file boots real serve/gateway CHILD
#: processes. It selects nothing and skips nothing; it lets the runner's tail
#: report name the class and a scheduler start these files first.
pytestmark = pytest.mark.e2e_child

#: A test takes 5 to 15 s at a load of 25, the first one the three boots more.
E2E_TEST_TIMEOUT_SECONDS = 120

#: The tests SPAWN a real backend, so they are refused by the root conftest's
#: backend-spawn arm unless they say so. The spawn IS the claim here.
_REAL_CHILD_SPAWN = pytest.mark.live_system_guard_bypass

#: Dialled from install A's environment, reading A's own `peers.json` for the
#: address and the credential. Prints one JSON object so the test can assert on
#: the answer rather than on an exit code.
_PING_SOURCE = """
import json, sys
from agent_runtime.install_roots import roots as paths
from agent_runtime.peer_calls import dial_peer

target = sys.argv[1] if len(sys.argv) > 1 else None
root = paths.store_root()
target = target or [p.peer_install_id for p in __import__(
    "agent_runtime.devices.gateway_peers", fromlist=["list_peers"]).list_peers(root)][0]
connection, hello = dial_peer(root, target, timeout_seconds=30.0)
try:
    connection.send({"jsonrpc": "2.0", "id": "ping-1", "method": "peer.ping",
                     "params": {"echo": "two-roots"}})
    while True:
        frame = connection.read_frame()
        if frame is None:
            raise SystemExit("connection closed before a reply")
        if frame.get("id") == "ping-1":
            break
finally:
    connection.close()
print(json.dumps({"hello": hello, "reply": frame}))
"""

_RETIRE_SOURCE = _PING_SOURCE.replace('"method": "peer.ping"', '"method": "runtime.agent.retire"').replace(
    '"params": {"echo": "two-roots"}', '"params": {"persona_instance_id": "whatever"}'
)


def _payload_of(stdout_payload: dict) -> str:
    return stdout_payload["join_payload"]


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


def _bound_machine(a, b) -> str:
    """B's machine id as the pairing bound it in A's store: the ``machine:`` segment of B's agents' addresses."""

    peers = json.loads((a.root / "gateway" / "peers.json").read_bytes().decode("utf-8"))["peers"]
    return peers[b.ready["install"]["install_id"]]["machine_id"]


_START_OWNER = """
from hermes_cli.gateway_runtime import ensure_gateway_runtime
from hermes_constants import get_hermes_home
ensure_gateway_runtime(get_hermes_home(), idle_exit=True, sessions_only=True)
"""


def _together(*calls) -> list:
    """What each call answers, all at once: processes that ask nothing of each other."""

    with ThreadPoolExecutor(len(calls)) as pool:
        return [future.result() for future in [pool.submit(call) for call in calls]]


def _join(host: _Install, guest: _Install) -> tuple[dict, dict]:
    """``host`` mints a code and ``guest`` spends it: both acks."""

    code, minted, output = host.cli("gateway", "peers", "pair", "--note", f"install {guest.name}")
    assert code == 0, output
    code, joined, output = guest.cli("gateway", "peers", "join", _payload_of(minted), "--timeout", "60")
    assert code == 0, output
    return minted, joined


def _rows(install: _Install) -> list[dict]:
    return install.cli("gateway", "peers", "list")[1]["items"]


def _events(install: _Install) -> set[str]:
    """The types on this install's event log since the test began."""

    with (install.root / "events.jsonl").open("rb") as log:
        log.seek(install.log_start)
        return {json.loads(line)["type"] for line in log.read().splitlines()}


def _cache_row(install: _Install, peer: _Install) -> dict:
    """One row of an install's ``peers_cache.json``, read off its own disk."""

    peers = json.loads((install.root / "gateway" / "peers_cache.json").read_text(encoding="utf-8"))["peers"]
    return peers[peer.ready["install"]["install_id"]]


@pytest.fixture(scope="module")
def _booted():
    """What this file's first test booted; ended after its last."""

    kept = SimpleNamespace(installs=[], model=None, owner=None)
    yield kept
    if kept.installs:
        kept.owner.result()
        from tests.agent_runtime.test_agent_messages_between_two_computers import _END_OWNER

        stop_together(kept.installs)
        kept.installs[1].python(_END_OWNER)
        kept.model.server.shutdown()


@pytest.fixture
def three_installs(_booted, tmp_path_factory):
    """A, B and C, no two of them paired. Chats run on the session owner; only B has an agent, ``dev``. They boot inside
    the first test that asks, whose environment holds no credential of this machine's."""

    from tests.agent_runtime.test_agent_messages_between_two_computers import _SEAT
    from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script
    from tests.agent_runtime.test_authority_turn_policy import _Model, _signed_in

    if not _booted.installs:
        folder, model = tmp_path_factory.mktemp("installs"), _Model()
        _Script(model).on("how did the build go?", text="green on both lanes")
        installs = [_Install(name, folder / name.lower()) for name in "ABC"]
        for install in installs:
            install.env.update(HERMES_SESSION_OWNER_CHATS="1", NO_PROXY="127.0.0.1,localhost",
                               HERMES_DISABLE_LAZY_INSTALLS="1", HERMES_KANBAN_DISPATCH_IN_GATEWAY="0")
        # In no workspace: in reach from every scope, so B's roster lists it.
        code, output = installs[1].python(_SEAT.replace('workspace_id="ws1"', "workspace_id=None"), "dev",
                                          _signed_in(model))
        assert code == 0, output
        boot_together(installs)
        _booted.installs, _booted.model = installs, model
        # B's chat owner takes 10 s to start: it does so while the tests without a chat run.
        _booted.owner = ThreadPoolExecutor(1).submit(installs[1].python, _START_OWNER)
    for install in _booted.installs:
        for name in ("peers", "peers_cache", "pairing", "devices"):
            (install.root / "gateway" / f"{name}.json").unlink(missing_ok=True)
        install.log_start = (install.root / "events.jsonl").stat().st_size
    return _booted.installs


@_REAL_CHILD_SPAWN
@pytest.mark.timeout(E2E_TEST_TIMEOUT_SECONDS)
def test_two_isolated_installs_pair_through_both_verbs_and_ping_across_the_edge(three_installs):
    """The ceremony, in the order an operator performs it."""

    a, b, _c = three_installs
    a_id, b_id = (install.ready["install"]["install_id"] for install in (a, b))

    # ── 0. Two installs, and they are genuinely two ──────────────────────────
    assert a.ready["runtime_root"] != b.ready["runtime_root"]
    assert a_id != b_id
    assert a.ready["gateway"]["outcome"] == b.ready["gateway"]["outcome"] == "listening"
    assert a.gateway_port != b.gateway_port
    # Two serves' one-owner locks are PER-ROOT, so there is no contention.
    assert a.ready["socket"]["outcome"] == b.ready["socket"]["outcome"] == "listening"
    # Each certificate is its own, so a fingerprint pinned for one install cannot authenticate the other.
    assert a.ready["gateway"]["cert_fingerprint"] != b.ready["gateway"]["cert_fingerprint"]

    # ── 1. The FIRST operator approval: A mints an invitation ────────────────
    code, minted, output = a.cli("gateway", "peers", "pair", "--note", "install B")
    assert code == 0, output
    assert minted["install_id"] == a_id
    assert len(minted["peer_code"]) == 8
    # The endpoint is the LIVE one: A's running listener, on the ephemeral port that exists nowhere else.
    assert minted["endpoint"]["source"] == "live"
    assert minted["endpoint"]["port"] == a.gateway_port
    # Nothing is paired yet: an invitation nobody accepts leaves no row.
    assert _rows(a) == []

    # ── 2. The SECOND operator approval: B accepts it, on the other install ──
    code, joined, output = b.cli("gateway", "peers", "join", _payload_of(minted), "--timeout", "60")
    assert code == 0, output
    assert joined["peer_install_id"] == a_id
    assert joined["cert_fingerprint"] == a.ready["gateway"]["cert_fingerprint"]
    assert joined["endpoints"] == [{"host": "127.0.0.1", "port": a.gateway_port}]
    assert joined["revoked"] is False
    # …and the ack names what the OTHER side now holds about B, so one command answers "is this edge symmetric".
    assert joined["this_install"]["install_id"] == b_id
    assert joined["this_install"]["endpoints"] == [{"host": "127.0.0.1", "port": b.gateway_port}]
    # D12: the one MEASURED address on this ack, what A's kernel says the accepted connection landed on; ``endpoints``
    # is what B dialled. They differ for a wildcard-bound install behind three interfaces.
    assert joined["reached_at"] == {"host": "127.0.0.1", "port": a.gateway_port}

    # R-D16: a handshake is a reachability fact on BOTH sides of it. A never runs a join and B never runs a listener
    # redemption, so only two roots show both halves. ``unreachable_since`` is cleared, not left beside the new word,
    # and the word is in the sidecar alone: no cache writer may open ``peers.json``, the trust half.
    for install, peer in ((a, b), (b, a)):
        row = _cache_row(install, peer)
        assert (row["reachability"], row["unreachable_since"]) == ("reachable", None), install.name
        assert "reachability" not in (install.root / "gateway" / "peers.json").read_text(encoding="utf-8")
        # …and on the log a stream consumer is watermark-gated on, from the process that wrote it: A's serve, B's CLI.
        assert "gateway.peer.reachability" in _events(install), install.name
    assert "gateway.peer.recorded" in _events(b)

    # ── 3. The code is spent: the same payload again writes nothing ──────────
    code, _payload, output = b.cli("gateway", "peers", "join", _payload_of(minted), "--timeout", "60")
    assert code != 0
    assert "refused the join" in output

    # ── 4. BOTH stores recorded the one edge, and no restart was needed to see it ─
    a_rows, b_rows, (code, output) = _together(lambda: _rows(a), lambda: _rows(b), lambda: b.python(_INSTALLS_SOURCE))
    assert [row["peer_install_id"] for row in a_rows] == [b_id]
    assert [row["peer_install_id"] for row in b_rows] == [a_id]
    assert code == 0 and [row["install_id"] for row in _last_json(output)["installs"]] == [a_id], output
    # A recorded where to dial B from what B asserted at join time, the ONLY way A could have learned it: B's registry
    # is on a root A cannot read.
    assert a_rows[0]["endpoints"] == [{"host": "127.0.0.1", "port": b.gateway_port}]
    assert a_rows[0]["cert_fingerprint"] == b.ready["gateway"]["cert_fingerprint"]

    # The secret was never printed by either verb. One edge, one credential, both ends holding the same digest.
    a_store, b_store = (json.loads((here.root / "gateway" / "peers.json").read_text(encoding="utf-8"))["peers"][there]
                        for here, there in ((a, b_id), (b, a_id)))
    assert a_store["secret_verifier"] == b_store["secret_verifier"]
    assert a_store["secret_verifier"] not in json.dumps([minted, joined, a_rows, b_rows])
    assert "secret_verifier" not in json.dumps(a_rows)

    # ── 5. peer.ping, A → B, over B's gateway listener; and the edge is one verb wide ─
    # The address comes from A's `peers.json` and from nowhere else: a registry lookup is not stale here, it is
    # impossible.
    (code, output), (retired, refusal) = _together(lambda: a.python(_PING_SOURCE), lambda: a.python(_RETIRE_SOURCE))
    assert code == 0, output
    answer = _last_json(output)
    assert answer["hello"]["event"] == "hello_ok"
    assert answer["hello"]["install"]["install_id"] == b_id  # A reached B and not itself
    assert answer["hello"]["transport"] == "gateway"
    assert answer["reply"]["result"]["pong"] is True
    assert answer["reply"]["result"]["echo"] == "two-roots"
    # B recognised A as the install A means to be, the question no client-side check can answer.
    assert answer["reply"]["result"]["peer"] == a_id
    assert retired == 0, refusal
    data = _last_json(refusal)["reply"]["error"]["data"]
    assert (data["reason"], data["caller"]) == ("scope_denied", "peer")

    # ── 6. B's operator cuts the edge, and A is refused at the door ──────────
    code, revoked, output = b.cli("gateway", "peers", "revoke", a_id)
    assert code == 0, output
    assert revoked["revoked"] is True
    assert revoked["scope"] == "this_install_only"
    (code, output), a_rows = _together(lambda: a.python(_PING_SOURCE), lambda: _rows(a))
    assert code != 0, output
    assert "no endpoint on" in output or "hello" not in output
    # A's own row is untouched: a revocation is one-sided, and B could not have written into A's store.
    assert a_rows[0]["revoked"] is False


# ══ S2 / S2b / S2c acceptance, across the same real installs ═════════════════


#: Only the real peer connection can establish the owner. Wait for the worker's
#: exit, since an accepted request alone says nothing about the saved thread.
_PEER_TURN_SOURCE = """
import json, sys
from contextlib import closing
from agent_runtime.chat_turn import PEER_CHAT_EXECUTE_METHOD
from agent_runtime.devices import peer_store_root
from agent_runtime.peer_calls import dial_peer
from agent_runtime.running_work.dispatch.agent_chat_dispatch import remote

params = remote.build_peer_execute_params("dispatch-thread-read", {
    "client_message_id": "agent-dispatch-dispatch-thread-read", "remote_target": sys.argv[2],
    "message": "how did the build go?", "new_session": True, "max_seconds": 60,
})
connection, _ = dial_peer(peer_store_root(), sys.argv[1], timeout_seconds=30.0)
with closing(connection):
    ack = remote._call(connection, "peer-exec-thread-read", PEER_CHAT_EXECUTE_METHOD, params)
    assert ack and "result" in ack, ack
    connection.set_timeout(120.0)
    result = remote._remote_reply_payload(connection, ack["result"]["request_id"])
    assert result and result["code"] == 0 and result["payload"] and result["payload"]["ok"], result
    print(json.dumps({"peer": ack["result"]["peer"], "session_id": result["payload"]["session_id"]}))
"""

#: Dialled from A with A's own peer row: one JSON-RPC call, one reply printed.
#: ``sys.argv[1]`` is the method and ``sys.argv[2]`` the params as JSON, so one
#: snippet serves the roster, the thread read and the announce.
_PEER_CALL_SOURCE = """
import json, sys
from agent_runtime.install_roots import roots as paths
from agent_runtime.devices import list_peers
from agent_runtime.vocabulary import call_peer_method

root = paths.store_root()
target = [p.peer_install_id for p in list_peers(root)][0]
outcome = call_peer_method(
    root, target, sys.argv[1], json.loads(sys.argv[2]),
    dial_timeout=30.0, reply_timeout=30.0,
)
print(json.dumps(outcome))
"""

#: A's own directory tool, read from A's environment. Proves the tool and the
#: resolver agree about which installs exist, on real stores.
_INSTALLS_SOURCE = """
import json
from tools.agent_chat_tool import agent_chat_installs
print(agent_chat_installs())
"""

@_REAL_CHILD_SPAWN
@pytest.mark.timeout(E2E_TEST_TIMEOUT_SECONDS)
def test_introduce_on_b_join_on_a_and_the_device_half_redeems(three_installs):
    """S2's acceptance, in the order the backend drives it.

    B runs ONE verb and prints one envelope; A joins from it with the account's
    attested fingerprint; the device half redeems against B as a phone would.
    Everything that follows — the expiry at both ends, the scoping refusal, the
    capabilities on the greeting — is asserted against two real serves rather
    than against a fake, because the whole point of ``introduce`` is that a
    machine on the other side of a grant can act on its output unattended.

    R-S2-4: the code is A's alone. A THIRD install spends it first and is refused with the words a code that never
    existed gets, so it cannot use the difference to learn a pairing is in flight; the code survives it for A.
    """

    a, b, c = three_installs
    a_install = a.ready["install"]["install_id"]

    # ── B introduces itself to A, for one account device, under one grant ────
    code, envelope, output = b.cli(
        "gateway",
        "introduce",
        "--for-install",
        a_install,
        "--for-device",
        "dev-acct-1",
        "--client-scope",
        "d" * 64,
        "--correlation",
        "g-two-roots-1",
    )
    assert code == 0, output
    assert envelope["kind"] == "gateway_introduction"
    assert envelope["install_id"] == b.ready["install"]["install_id"]
    assert envelope["correlation"] == "g-two-roots-1"
    assert envelope["endpoints_source"] == "live"
    assert envelope["cert_fingerprint"] == b.ready["gateway"]["cert_fingerprint"]
    # The launcher POSTs this object verbatim; its key set is the backend's.
    assert set(envelope["grant_payload"]) == {
        "peer_join_payload",
        "device_pair_payload",
        "install_id",
        "endpoints",
        "cert_fingerprint",
        "correlation",
    }

    # ── C, whom B did not mean, spends the code first ────────────────────────
    code, _joined, output = c.cli(
        "gateway", "peers", "join", envelope["grant_payload"]["peer_join_payload"], "--timeout", "60"
    )
    assert code != 0
    assert "refused the join" in output
    assert _rows(b) == []

    # ── A joins with the fingerprint the ACCOUNT attests ─────────────────────
    code, joined, output = a.cli(
        "gateway",
        "peers",
        "join",
        envelope["grant_payload"]["peer_join_payload"],
        "--expect-fingerprint",
        b.ready["gateway"]["cert_fingerprint"],
        "--correlation",
        "g-two-roots-1",
        "--timeout",
        "60",
    )
    assert code == 0, output
    assert joined["peer_install_id"] == b.ready["install"]["install_id"]
    assert joined["fingerprint_attested"] is True
    assert joined["correlation"] == "g-two-roots-1"

    # ── ONE expiry, both ends ───────────────────────────────────────────────
    # A read it off the ``hello_ok.peered`` frame; B computed it at redemption.
    # Two ends that each derived their own would lapse minutes — or, with a
    # skewed clock, days — apart.
    [a_row], [b_row] = _together(lambda: _rows(a), lambda: _rows(b))
    assert b_row["peer_install_id"] == a_install
    assert a_row["expires_at"] == b_row["expires_at"]
    assert a_row["expires_at"] and a_row["expired"] is False
    assert a_row["usable"] is True
    # ~30 days out, as a window rather than an equality.
    lifetime = datetime.fromisoformat(a_row["expires_at"]) - datetime.now(UTC)
    assert 29 * 86400 < lifetime.total_seconds() <= 30 * 86400

    # ── the device half redeems against B, as a phone would ─────────────────
    scanned = json.loads(envelope["grant_payload"]["device_pair_payload"])
    from agent_runtime.serve import ServeSocketClient

    connection = ServeSocketClient(
        scanned["host"],
        int(scanned["port"]),
        timeout_seconds=30.0,
        tls=True,
        cert_fingerprint=scanned["cert_fingerprint"],
    )
    try:
        connection.connect()
        reply = pair_hello(connection, pairing_code=scanned["code"], client="the phone")
    finally:
        connection.close()
    assert reply["event"] == "hello_ok", reply
    assert reply["paired"]["tier"] == "console"

    (_c, devices, _o), (code, output) = _together(
        lambda: b.cli("gateway", "devices", "list"), lambda: a.python(_PING_SOURCE)
    )
    device = devices["items"][0]
    # The ACCOUNT's device id, carried onto the row as a label. It is the join
    # key an operator's sheet relates this row by, and nothing authenticates
    # against it — the row's own id was minted here.
    assert device["account_device_id"] == "dev-acct-1"
    assert device["device_id"].startswith("dev_")
    assert device["expires_at"] and device["expired"] is False

    # ── the edge works, and the greeting feature-detects ────────────────────
    assert code == 0, output
    answer = _last_json(output)
    assert answer["reply"]["result"]["pong"] is True
    from agent_runtime.devices import GATEWAY_CAPABILITIES

    # The vocabulary test pins the sorted words. Both live surfaces must publish them verbatim.
    assert b.ready["gateway"]["capabilities"] == list(GATEWAY_CAPABILITIES)
    assert answer["hello"]["gateway"]["capabilities"] == b.ready["gateway"]["capabilities"]


@_REAL_CHILD_SPAWN
@pytest.mark.timeout(E2E_TEST_TIMEOUT_SECONDS)
def test_the_roster_and_one_far_thread_cross_the_wire_on_real_serves(three_installs):
    """A creates a thread on B, whose chats run on its session owner, and reads it back. C is paired too, but cannot
    read A's thread, and nobody reads the one a person of B wrote."""
    from tests.agent_runtime.test_agent_messages_between_two_computers import _TELL

    a, b, c = three_installs
    for _minted, joined in (_join(b, a), _join(b, c)):
        assert joined["peer_install_id"] == b.ready["install"]["install_id"]

    # ── who is on B ─────────────────────────────────────────────────────
    code, output = a.python(_PEER_CALL_SOURCE, "peer.roster.list", "{}")
    assert code == 0, output
    roster = _last_json(output)
    assert "refusal" not in roster, roster
    rows = roster["result"]["rows"]
    assert [row["persona_id"] for row in rows] == ["dev"], roster
    row = rows[0]
    # Exactly the projection fields — no session id, no transcript, no path.
    assert set(row) == {
        "handle",
        "persona_id",
        "label",
        "is_canonical_primary",
        "last_turn_at",
        "workspace_id",
        "address",
    }
    # B stamps its OWN address on its row: B's machine, the shared namespace, B's instance.
    from agent_runtime.vocabulary import address

    far = address.parse(row["address"])
    assert far.get(address.Kind.PERSONA_INSTANCE) == row["handle"]
    assert far.get(address.Kind.MACHINE).startswith("mach_")
    assert roster["result"]["peer"] == a.ready["install"]["install_id"]

    # A's turn, and a person of B's in a chat of their own.
    (code, output), (told, local) = _together(
        lambda: a.python(_PEER_TURN_SOURCE, b.ready["install"]["install_id"], row["handle"]),
        lambda: b.python(_TELL, "dev", "private local message"),
    )
    assert code == 0, output
    assert told == 0, local
    created = _last_json(output)
    assert created["peer"] == a.ready["install"]["install_id"]

    def read_thread(caller, session_id):
        code, output = caller.python(
            _PEER_CALL_SOURCE, "peer.thread.read", json.dumps({"target": "dev", "session_id": session_id})
        )
        assert code == 0, output
        return _last_json(output)

    thread = read_thread(a, created["session_id"])
    assert "refusal" not in thread, thread
    result = thread["result"]
    assert result["ok"] is True
    assert result["has_thread"] is True
    assert result["session_id"] == created["session_id"]
    assert [message["text"] for message in result["messages"]] == [
        "how did the build go?",
        "green on both lanes",
    ]
    assert result["peer"] == a.ready["install"]["install_id"]

    foreign = (
        (c, created["session_id"]),
        (a, _last_json(local)["chat"]),
        (a, "persona_chat_somebody_else_0123456789ab"),
    )
    for (caller, session_id), refused in zip(foreign, _together(*(partial(read_thread, *asked) for asked in foreign))):
        assert "refusal" in refused, (caller.name, session_id, refused)
        assert refused["refusal"]["reason"] == "foreign_session", (caller.name, session_id, refused)
        assert "result" not in refused
        assert "private local message" not in str(refused)
        assert "how did the build go?" not in str(refused)
        assert "green on both lanes" not in str(refused)

    # ── A's directory tool sees B, and caches its roster ────────────────
    code, output = a.python(_INSTALLS_SOURCE)
    assert code == 0, output
    installs = _last_json(output)
    assert installs["count"] == 1
    assert installs["installs"][0]["install_id"] == (
        b.ready["install"]["install_id"]
    )
    # No ``usable`` key, and its absence is the contract: this list IS
    # ``usable_peers``, so every row in it is usable by construction and a
    # flag would be a column that is always true. ``peers list`` is the
    # surface that shows the unusable ones with their reason.
    assert installs["installs"][0]["ref"]
    assert installs["installs"][0]["reachability"] in {
        "unknown",
        "reachable",
        "unreachable",
    }


@_REAL_CHILD_SPAWN
@pytest.mark.timeout(E2E_TEST_TIMEOUT_SECONDS)
def test_a_revoke_on_b_reaches_a_as_revoked_you_before_the_next_send(three_installs):
    """S2c's acceptance (R-IP12 E3 + R-S2-15), end to end.

    Before the announce edge, a revoke on the far side was indistinguishable
    from that install being down: the send was written, the dial was attempted,
    and the refusal arrived after the work. Here B's revoke tells A first — over
    the still-working edge, because the announce goes out BEFORE the local write
    — and A's very next resolution refuses deterministically, with a reason that
    names whose decision it was.

    R-D3 on the way: the edge lands even though the address A is offered FIRST cannot be reached. A machine with several
    adapters cannot know which of its addresses the far side reaches, so it advertises a list and the joining side walks
    it. ``192.0.2.1`` is TEST-NET-1 (RFC 5737), routed nowhere, so the dial fails as a wrong LAN address does and not as
    a closed port. The rest of the payload is the one B minted.
    """

    a, b, _c = three_installs

    _code, minted, _o = b.cli("gateway", "peers", "pair")
    payload = json.loads(_payload_of(minted))
    b_address = {"host": "127.0.0.1", "port": b.gateway_port}
    assert payload["endpoints"] == [b_address]
    # ``host``/``port`` stay equal to ``endpoints[0]``, the contract the far side reads, so a join that only consulted
    # the legacy keys fails here.
    payload.update(host="192.0.2.1", endpoints=[{**b_address, "host": "192.0.2.1"}, b_address])
    code, joined, output = a.cli("gateway", "peers", "join", json.dumps(payload), "--timeout", "5")
    assert code == 0, output
    assert joined["peer_install_id"] == b.ready["install"]["install_id"]
    # The row holds the candidate that ANSWERED, or every later dial would start with a failure this run proved.
    assert joined["endpoints"] == [b_address]

    # A dials once so B knows where to reach it back (the hello refreshes B's
    # cache with A's own endpoints — the S2c edge that makes the announce
    # possible at all).
    code, output = a.python(_PING_SOURCE)
    assert code == 0, output

    code, revoked, output = b.cli(
        "gateway", "peers", "revoke", a.ready["install"]["install_id"]
    )
    assert code == 0, output
    assert revoked["revoked"] is True
    assert revoked["announced"] is True, revoked

    # A heard it — in its CACHE, and only there. B has no authority over A's
    # credential and did not touch it.
    heard = _cache_row(a, b)
    assert heard["revoked_you"] is True
    assert heard["revoked_you_at"]

    # …and the next send refuses on that word, deterministically.
    [a_row], (code, output) = _together(lambda: _rows(a), lambda: a.python(
        """
import json
from agent_runtime.install_roots import roots as paths
from agent_runtime.install_roots import here
from agent_runtime.vocabulary import Kind
from agent_runtime.running_work.dispatch.agent_request_route import route
from agent_runtime.devices import list_peers
machine = [p.machine_id for p in list_peers(paths.store_root())][0]
outcome = route(f"machine:{machine}/namespace:{here().get(Kind.NAMESPACE)}/persona-instance:dev")
print(json.dumps({"reason": getattr(outcome, "reason", None)}))
"""
    ))
    assert a_row["revoked"] is False
    assert a_row["usable"] is False
    assert a_row["unusable_reason"] == "peer_revoked_you"
    assert code == 0, output
    assert _last_json(output)["reason"] == "peer_revoked_you"


# ══ A request to an agent there, and nothing else ════════════════════════════


#: Dialled from install A's environment. Routes B's agent address (argv: B's
#: machine id) through the SAME route the tool uses, dials with the SAME `dial_peer` the
#: ping above uses, and reads the turn's frames with the same rule the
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

@_REAL_CHILD_SPAWN
@pytest.mark.timeout(E2E_TEST_TIMEOUT_SECONDS)
def test_a_request_crosses_the_edge_and_nothing_else_does_until_it_is_revoked(three_installs):
    """C answers out of its own roster (it has no ``dev``, so no model turn is run here; an agent's reply across the edge
    is ``test_agent_messages_between_two_computers``'s), the edge carries no
    console verb, and nothing printed holds its secret. A revocation is one-sided, so this is A's own row being cut:
    the send is refused at resolution, which is what makes it cost no attempt."""

    a, _b, b = three_installs  # C, the one without an agent
    a_id, b_id = (install.ready["install"]["install_id"] for install in (a, b))

    _join(a, b)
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
