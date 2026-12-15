"""Gateway Stage 8: the two ``fetch``-family verbs at the dispatcher.

The predicate is pinned in ``test_media_handles.py`` and the wire in
``test_gateway_media_fetch_e2e.py``. What is pinned HERE is the layer between:
the refusal frames a client decoder branches on, the tier declaration, and the
manifest arithmetic — a set that grew and an integer that did not.
"""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest

from tests.agent_runtime.peer_calls._bound_computer import caller_context
from agent_runtime.serve import serve_rpc
from agent_runtime.chats import chat_live_log

from agent_runtime.devices.media_handles import artifacts, digests, grammar
from agent_runtime.chat_tools import REASON_SCOPE_DENIED
from agent_runtime.vocabulary import (
    CALLER_COMPUTER,
    CALLER_DEVICE,
    CALLER_PEER,
    STDIO_OWNER,
    TIER_CONSOLE,
    TRANSPORT_GATEWAY,
    UNKNOWN_CALLER,
    RpcCaller,
)
from tests.agent_runtime._serve_rpc_manifest import expected_manifest

#: Paired devices here are bound to an account, as account pairing binds them.
pytestmark = pytest.mark.usefixtures("bound_device_scope")


INDEX = "runtime.media.index"
GET = "runtime.media.get"

PEER = RpcCaller(
    kind=CALLER_PEER,
    connection_key="c1",
    transport=TRANSPORT_GATEWAY,
    peer_install_id="inst_far_away",
)


def _device(tier: str = TIER_CONSOLE) -> RpcCaller:
    return RpcCaller(
        kind=CALLER_DEVICE,
        connection_key="c1",
        transport=TRANSPORT_GATEWAY,
        device_id="dev_phone",
        device_tier=tier,
    )


def _call(method: str, params: dict | None = None, *, caller=STDIO_OWNER) -> dict:
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "m1", "method": method, "params": params or {}},
        caller_context(caller),
    )


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    """Point THIS process's live-log resolution at a sandbox and seed it.

    Through ``capture_chat_live_log_root`` rather than by monkeypatching a path
    into ``media_handles``: the whole design claim is that the scope is derived
    from the mirror's OWN resolution, and a test that reached around it would
    prove something else.
    """

    chat_live_log.reset_chat_live_log_state()
    digests.MEMO.clear()
    chat_live_log.capture_chat_live_log_root(head_home=tmp_path)
    # The mirror's chat resolves to this head's store, so a paired device's owner check can read it
    # (an unresolvable chat is refused to an account, RT-PKG-A-CHATS-PICTURES-AND-FILES-BY-HANDLE-CHECK-WHICH-ACCOUNT-ASKS).
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path))

    payload = b"\x89PNG\r\n\x1a\n" + b"proof-bytes" * 40
    shot = tmp_path / "artifacts" / "stagec_proof.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(payload)

    logs = tmp_path / chat_live_log.CHAT_LIVE_LOG_DIRNAME
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "persona_chat_test.jsonl").write_text(
        json.dumps(
            {
                "ts": "2026-08-28T00:00:00Z",
                "kind": "message",
                "role": "agent",
                "text": f"proof captured\n\nMEDIA:{shot}\n\nok=true",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    try:
        yield shot, payload
    finally:
        chat_live_log.reset_chat_live_log_state()
        digests.MEMO.clear()


# ── the index ───────────────────────────────────────────────────────────────


def test_the_index_names_the_artifact_the_cap_and_what_the_scan_cost(seeded):
    shot, payload = seeded

    result = _call(INDEX)["result"]

    assert result["contract"] == serve_rpc.MEDIA_CONTRACT
    assert result["cap_bytes"] == grammar.MAX_FETCH_BYTES
    assert result["truncated"] is False
    # Stage P4 added the second source's counter. ``completions: 0`` is the
    # honest reading of a machine that has dispatched nothing across an install
    # boundary, and it is STATED rather than absent so a client can tell "no
    # remote pictures" from "this runtime never derives them".
    assert result["scanned"] == {"logs": 1, "declarations": 1, "completions": 0}
    assert result["artifacts"] == [
        {
            "handle": "sha256:" + hashlib.sha256(payload).hexdigest(),
            "reference": str(shot),
            "media_type": "image/png",
            "size_bytes": len(payload),
            "fetchable": True,
            "kind": "image",
            # Stage P4, and present on EVERY row for ``peer.ping``'s reason: a
            # client must never read a fact out of a key's absence.
            "remote": False,
            # Stated on every row for the same reason; a picture is never saved back.
            "writable": False,
        }
    ]


def test_the_index_takes_no_argument_that_could_narrow_or_widen_its_scope(seeded):
    """A path, a directory and a chat id are all ignored rather than honoured.
    A verb whose scope a caller can narrow is a verb whose scope a caller can
    WIDEN the day the narrowing argument is mis-parsed."""

    hostile = _call(
        INDEX, {"path": "C:\\Windows", "root": "/", "session_id": "anything"}
    )["result"]

    assert hostile["artifacts"] == _call(INDEX)["result"]["artifacts"]


def test_an_index_with_no_mirror_is_an_empty_list_not_an_error(tmp_path):
    chat_live_log.reset_chat_live_log_state()
    chat_live_log.capture_chat_live_log_root(head_home=tmp_path / "empty")
    try:
        result = _call(INDEX)["result"]
    finally:
        chat_live_log.reset_chat_live_log_state()

    assert result["artifacts"] == []
    assert result["truncated"] is False


# ── the fetch ───────────────────────────────────────────────────────────────


def test_a_handle_from_the_index_comes_back_as_the_bytes_on_disk(seeded):
    shot, payload = seeded
    handle = _call(INDEX)["result"]["artifacts"][0]["handle"]

    result = _call(GET, {"handle": handle})["result"]

    assert result["handle"] == handle
    assert result["media_type"] == "image/png"
    assert result["encoding"] == "base64"
    assert result["size_bytes"] == len(payload)
    decoded = base64.b64decode(result["data"])
    assert decoded == payload == shot.read_bytes()
    assert grammar.handle_for_bytes(decoded) == handle


def test_a_PATH_is_refused_typed_and_the_message_says_what_the_lane_takes(seeded):
    shot, _ = seeded

    for hostile in (
        str(shot),
        "..\\..\\..\\Windows\\win.ini",
        "/etc/passwd",
        "sha256:" + "z" * 64,
        "",
        7,
        None,
    ):
        reply = _call(GET, {"handle": hostile})
        assert reply["error"]["data"]["reason"] == grammar.REASON_HANDLE_INVALID, hostile


def test_a_missing_handle_is_an_invalid_params_and_not_a_scan(seeded):
    reply = _call(GET, {})

    assert reply["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS
    assert reply["error"]["data"]["reason"] == grammar.REASON_HANDLE_INVALID


def test_a_well_formed_handle_nobody_declared_is_unknown(seeded):
    reply = _call(GET, {"handle": "sha256:" + "0" * 64})

    assert reply["error"]["data"] == {"reason": grammar.REASON_UNKNOWN_HANDLE}


def test_an_over_cap_artifact_is_refused_with_the_cap_NAMED(tmp_path):
    chat_live_log.reset_chat_live_log_state()
    digests.MEMO.clear()
    chat_live_log.capture_chat_live_log_root(head_home=tmp_path)
    big = tmp_path / "huge.png"
    size = grammar.MAX_FETCH_BYTES + 7
    big.write_bytes(b"\x00" * size)
    logs = tmp_path / chat_live_log.CHAT_LIVE_LOG_DIRNAME
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "s.jsonl").write_text(
        json.dumps({"kind": "message", "role": "agent", "text": f"MEDIA:{big}"}) + "\n",
        encoding="utf-8",
    )
    try:
        indexed = _call(INDEX)["result"]["artifacts"][0]
        reply = _call(GET, {"handle": indexed["handle"]})
    finally:
        chat_live_log.reset_chat_live_log_state()
        digests.MEMO.clear()

    # The index already said so, so a client need never spend the round trip…
    assert indexed["fetchable"] is False
    assert indexed["size_bytes"] == size
    # …and the fetch says it too, because a client is free to ignore an index it
    # did not read. The NUMBER is on the frame: a cap a client has to guess is a
    # cap it will guess wrong.
    assert reply["error"]["data"] == {
        "reason": grammar.REASON_ARTIFACT_TOO_LARGE,
        "cap_bytes": grammar.MAX_FETCH_BYTES,
        "size_bytes": size,
    }


def test_an_artifact_that_vanished_between_index_and_fetch_is_unreadable(seeded):
    shot, _ = seeded
    handle = _call(INDEX)["result"]["artifacts"][0]["handle"]
    shot.unlink()

    reply = _call(GET, {"handle": handle})

    # It is gone from the derivation too, so the scope answers first — and that
    # is the right answer: the handle names bytes this install no longer has.
    assert reply["error"]["data"]["reason"] == grammar.REASON_UNKNOWN_HANDLE


def test_a_malformed_correlation_id_is_refused_at_the_same_boundary_as_every_write(
    seeded,
):
    for method in (INDEX, GET):
        reply = _call(method, {"handle": "sha256:" + "0" * 64, "correlation_id": "a b"})
        assert reply["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS
        assert (
            reply["error"]["data"]["reason"] == serve_rpc.CORRELATION_ID_INVALID_REASON
        )


def test_a_correlation_id_rides_both_replies_back(seeded):
    handle = _call(INDEX, {"correlation_id": "gesture-1"})["result"]
    assert handle["correlation_id"] == "gesture-1"
    fetched = _call(
        GET, {"handle": handle["artifacts"][0]["handle"], "correlation_id": "gesture-2"}
    )["result"]
    assert fetched["correlation_id"] == "gesture-2"


# ── who may call it ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("method", [INDEX, GET])
def test_an_unknown_caller_is_refused_at_the_CHOKEPOINT_before_any_scan(
    method, monkeypatch
):
    """The reason the tier is ``console`` and not ``read``. The read arm is open
    to everyone including ``unknown`` — deliberately, and A5 kept it — so a read
    tier here would have let a caller the transport could not place pull files
    off the disk."""

    def _explode(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError("a refused caller reached the derivation")

    monkeypatch.setattr("agent_runtime.devices.media_handles.scope.build_media_scope", _explode)

    reply = serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "m1", "method": method, "params": {}},
        serve_rpc.RpcContext(caller=UNKNOWN_CALLER),
    )

    assert reply["error"]["data"] == {
        "reason": REASON_SCOPE_DENIED,
        "tier": TIER_CONSOLE,
        "caller": UNKNOWN_CALLER.kind,
    }


def test_a_console_device_may_fetch_because_that_is_what_the_stage_is_for(seeded):
    handle = _call(INDEX, caller=_device(TIER_CONSOLE))["result"]["artifacts"][0][
        "handle"
    ]
    reply = _call(GET, {"handle": handle}, caller=_device(TIER_CONSOLE))

    assert base64.b64decode(reply["result"]["data"]) == seeded[1]


@pytest.mark.parametrize("method", [INDEX, GET])
def test_a_peer_is_refused_and_the_allowlist_was_not_touched_to_arrange_it(method):
    """Registering a verb excludes it from the peer surface BY CONSTRUCTION.
    Stage 6's iterated registry test asserts the rule; this asserts the frame a
    cross-install caller actually receives."""

    from agent_runtime.chat_tools import PEER_METHOD_ALLOWLIST

    assert method not in PEER_METHOD_ALLOWLIST

    reply = _call(method, {"handle": "sha256:" + "0" * 64}, caller=PEER)

    assert reply["error"]["data"] == {
        "reason": REASON_SCOPE_DENIED,
        "tier": TIER_CONSOLE,
        "caller": CALLER_PEER,
    }


# ── the manifest arithmetic ─────────────────────────────────────────────────


def test_the_family_joined_the_set_without_moving_the_integer():
    manifest = serve_rpc.manifest()

    assert {INDEX, GET} <= set(manifest["methods"])
    assert manifest["tiers"][INDEX] == TIER_CONSOLE
    assert manifest["tiers"][GET] == TIER_CONSOLE
    assert manifest["contract"] == 1
    assert serve_rpc.RPC_CONTRACT_VERSION == 1
    # R-C8 joined params to the shape, additively: a client that ignores
    # the key keeps working, which is the same rule the set and the map already
    # ride under.
    # The top-level key set is the expectation file's, written by its producer
    # (`python -m tests.agent_runtime._serve_rpc_manifest --write`): a new additive
    # key edits that one file, never this line.
    assert set(manifest) == set(expected_manifest())


# ── Stage P4: peer.media.get, and the proxy arm on runtime.media.get ─────────
#
# The keyhole and the door it is a keyhole in. What is pinned here is the
# dispatcher layer for both: who is turned away, what a path-shaped argument
# lands in, and — the property the whole lane's acyclicity rests on — that the
# peer verb resolves the LOCAL half of the scope and nothing else.

PEER_GET = "peer.media.get"


def _peer_call(params: dict, rid: str = "p1") -> dict:
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": rid, "method": PEER_GET, "params": params},
        serve_rpc.RpcContext(caller=PEER, transport=TRANSPORT_GATEWAY),
    )


def _far_completions(monkeypatch, handle: str, size: int) -> None:
    """Stand a stored cross-install map in front of the scope derivation.

    Patched at ``dispatch_store.db``'s function rather than at the scope's
    parameter, so what is exercised is the wiring ``build_media_scope`` actually
    uses in production — the seam a test that passed ``remote_completions=``
    directly would step around.
    """

    monkeypatch.setattr(
        "agent_runtime.running_work.dispatch.dispatch_store.db.remote_media_completions",
        lambda **_k: [
            {
                "dispatch_id": "d1",
                "peer_install_id": "install-b",
                # The chat the reply was forged into, the seeded mirror's (its account's to read).
                "sender_session_id": "persona_chat_test",
                "media": [
                    {
                        "reference": "X:\\Eternia\\artifacts\\on-b.png",
                        "handle": handle,
                        "media_type": "image/png",
                        "size_bytes": size,
                    }
                ],
            }
        ],
    )


def test_the_peer_keyhole_serves_a_local_artifact_to_a_paired_install(seeded, tmp_path):
    from contextlib import closing
    from hermes_state import SessionDB

    with closing(SessionDB(tmp_path / "state.db")) as db:
        db.create_session("persona_chat_test", source="mission_chat",
                          model_config={"peer_install_id": PEER.peer_install_id})
    reply = _peer_call({"handle": "sha256:" + hashlib.sha256(seeded[1]).hexdigest()})

    assert base64.b64decode(reply["result"]["data"]) == seeded[1]
    assert reply["result"]["encoding"] == "base64"
    # Echoed for ``peer.ping``'s reason: the dialler confirms it was recognised
    # as the install it meant to be, which no client-side check can tell it.
    assert reply["result"]["peer"] == "inst_far_away"


def test_the_peer_keyhole_refuses_a_caller_that_proved_no_install(seeded):
    """A local console client is refused too, and that is the case worth
    spelling: it already has ``runtime.media.get``, whose scope is strictly
    larger."""

    reply = _call(
        PEER_GET, {"handle": "sha256:" + hashlib.sha256(seeded[1]).hexdigest()}
    )

    assert reply["error"]["data"]["reason"] == serve_rpc.PEER_CHAT_NOT_A_PEER_REASON


def test_the_peer_keyhole_takes_a_handle_and_never_a_path(seeded):
    reply = _peer_call({"handle": str(seeded[0])}, rid="p2")

    assert reply["error"]["data"] == {"reason": grammar.REASON_HANDLE_INVALID}


def test_the_peer_keyhole_resolves_no_remote_row_so_the_lane_cannot_chain(
    seeded, monkeypatch
):
    """THE acyclicity pin. A handle this install holds only as a REMOTE row —
    one it learned from a third install — is ``unknown_handle`` to a peer, not
    a second proxy hop. So there is no A to B to C fan-out to bound, and no way
    for two paired installs to bounce a fetch between them."""

    far = "sha256:" + "b" * 64
    _far_completions(monkeypatch, far, 64)

    # This install DOES hold it in scope for its own console client — the row
    # resolves and the fetch gets as far as the proxy…
    local_view = _call(GET, {"handle": far})
    assert local_view["error"]["data"]["reason"] != grammar.REASON_UNKNOWN_HANDLE

    # …and a peer asking for the same handle is told nobody HERE has those bytes.
    reply = _peer_call({"handle": far}, rid="p3")

    assert reply["error"]["data"] == {"reason": grammar.REASON_UNKNOWN_HANDLE}


def test_the_index_names_a_remote_row_without_claiming_a_local_path(
    seeded, monkeypatch
):
    far = "sha256:" + "c" * 64
    _far_completions(monkeypatch, far, 64)

    rows = _call(INDEX)["result"]

    remote = [row for row in rows["artifacts"] if row["remote"]]
    assert remote == [
        {
            "handle": far,
            "reference": "X:\\Eternia\\artifacts\\on-b.png",
            "media_type": "image/png",
            "size_bytes": 64,
            "fetchable": True,
            "kind": "image",
            "remote": True,
            "peer_install_id": "install-b",
            # No file here to save to: a remote row is never writable, and says so.
            "writable": False,
        }
    ]
    # The local artifact is still there and still says it is local.
    assert any(row["remote"] is False for row in rows["artifacts"])
    assert rows["scanned"]["completions"] == 1


def test_a_console_client_fetching_a_remote_handle_is_answered_by_the_proxy(
    seeded, monkeypatch
):
    """The arm's whole point: the reply is shaped exactly like a local one, so a
    client cannot tell a proxied artifact from a local one and has nothing it
    would do differently if it could."""

    from agent_runtime.devices import media_proxy

    bytes_on_b = b"\x89PNG\r\n\x1a\n" + b"over-there" * 7
    far = "sha256:" + hashlib.sha256(bytes_on_b).hexdigest()
    _far_completions(monkeypatch, far, len(bytes_on_b))
    monkeypatch.setattr(
        media_proxy, "fetch_remote_artifact", lambda artifact, **_k: bytes_on_b
    )

    reply = _call(GET, {"handle": far}, caller=_device(TIER_CONSOLE))["result"]

    assert base64.b64decode(reply["data"]) == bytes_on_b
    assert reply["handle"] == far
    assert reply["media_type"] == "image/png"
    assert set(reply) == {
        "contract",
        "handle",
        "media_type",
        "size_bytes",
        "encoding",
        "data",
    }


def test_a_proxy_refusal_reaches_the_client_as_the_lanes_own_typed_frame(
    seeded, monkeypatch
):
    from agent_runtime.devices import media_proxy

    far = "sha256:" + "d" * 64
    _far_completions(monkeypatch, far, 64)
    monkeypatch.setattr(
        media_proxy,
        "fetch_remote_artifact",
        lambda artifact, **_k: artifacts.MediaRefusal(
            media_proxy.REASON_PEER_UNREACHABLE, {"peer_install_id": "install-b"}
        ),
    )

    reply = _call(GET, {"handle": far})

    assert reply["error"]["data"] == {
        "reason": media_proxy.REASON_PEER_UNREACHABLE,
        "peer_install_id": "install-b",
    }


def test_the_keyhole_joined_the_manifest_without_moving_the_integer():
    manifest = serve_rpc.manifest()

    assert PEER_GET in manifest["methods"]
    assert manifest["tiers"][PEER_GET] == TIER_CONSOLE
    assert manifest["contract"] == 1


# ── the proxy dial is not the reader's to wait on ────────────────────────────
#
# Stage P4 shipped the arm INLINE and filed the gap: a remote handle whose peer
# is switched off parks the reader for the proxy's own timeouts, and every other
# request that client has in flight waits behind a machine that is not even on.
# What is pinned below is the property, not the mechanism — a second request on
# the SAME reader is answered while the dial is still parked — so the seam under
# it can be re-shaped without rewriting the test that says why it exists.


def _read_reply(connection, rid: str, *, limit: int = 200, skipped=None) -> dict:
    """The next frame carrying THIS rid, skipping whatever else arrives.

    Which is the client behaviour the deferral assumes and JSON-RPC 2.0 §6
    already requires: a response may arrive in any order and is correlated by
    id. ``media_proxy._ask`` and ``test_serve_gateway_lane._rpc`` both already
    read this way.

    ``skipped`` collects what was passed over, so the caller can assert about
    what the wire did NOT carry — which is the only way to catch a sentinel
    leaking onto it: a frame with no ``id`` is invisible to every correlating
    client and would be a silent contract breach rather than a failure.
    """

    for _ in range(limit):
        frame = connection.read_frame()
        if frame is None:
            raise AssertionError(f"connection closed before a reply to {rid!r}")
        if frame.get("id") == rid:
            return frame
        if skipped is not None:
            skipped.append(frame)
    raise AssertionError(f"no reply to {rid!r} within {limit} frames")


def test_a_deferred_handler_fault_is_the_typed_frame_it_would_be_inline(seeded):
    """``handle_request``'s boundary has already returned by the time a deferred
    body runs, so the wrapper carries its own copy of it. Without one, a raise on
    a pool worker is a client waiting forever for a frame nobody writes."""

    def _explodes() -> dict:
        raise RuntimeError("the peer edge blew up mid-fetch")

    frame = serve_rpc.deferred_reply("m9", GET, _explodes)()

    assert frame["id"] == "m9"
    assert frame["error"]["code"] == serve_rpc.ERR_HANDLER_FAILED
    assert frame["error"]["data"] == {"reason": "handler_failed", "method": GET}
    # And a body that returns normally is passed through untouched.
    assert serve_rpc.deferred_reply("m9", GET, lambda: {"ok": 1})() == {"ok": 1}


def test_a_peer_that_never_answers_no_longer_delays_the_next_request(
    seeded, monkeypatch
):
    """THE row. One connection, one reader, two requests: the first is a remote
    handle whose dial is parked forever, the second is an ordinary read. The
    read is answered while the dial is still parked, and the media reply lands
    afterwards on its own id — unchanged in shape, only in arrival order."""

    import threading

    from agent_runtime.devices import media_proxy
    from tests.agent_runtime.test_serve_socket_lane import (
        WAIT,
        client,
        running_serve,
    )

    far = "sha256:" + "e" * 64
    _far_completions(monkeypatch, far, 64)

    parked = threading.Event()
    release = threading.Event()

    def _never_answers(peer_install_id: str):
        parked.set()
        release.wait(WAIT)
        raise ConnectionError("the peer is switched off")

    monkeypatch.setattr(media_proxy, "_dial_peer", _never_answers)

    with running_serve() as handle:
        with client(handle) as (connection, _hello):
            connection.send(
                {"jsonrpc": "2.0", "id": "m-far", "method": GET,
                 "params": {"handle": far}}
            )
            assert parked.wait(WAIT), "the proxy never dialled"

            connection.send(
                {"jsonrpc": "2.0", "id": "m-index", "method": INDEX, "params": {}}
            )
            skipped: list[dict] = []
            answered = _read_reply(connection, "m-index", skipped=skipped)
            assert "result" in answered, answered
            # And the dial is STILL parked — the read did not overtake a reply
            # that had already been produced.
            assert not release.is_set()

            release.set()
            media = _read_reply(connection, "m-far", skipped=skipped)

    # Nothing stood in for the deferred reply on the wire. The sentinel is an
    # instruction to the dispatcher, not a frame; a client that received it
    # would file an id-less object it can never correlate or discard.
    assert serve_rpc.DEFERRED not in skipped

    assert media["error"]["data"] == {
        "reason": media_proxy.REASON_PEER_UNREACHABLE,
        "peer_install_id": "install-b",
    }


# ── a computer driving this phone (RT-FU-A-COMPUTER-USING-A-PHONES-AGENTS-IS-HANDED-THE-PICTURES-IN-THE-CHATS-IT-MAY-READ)
#
# The account grant keeps the whole index. The Look and Run chats grants (review w1122b.5's narrow
# index of chat pictures) left in RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN:
# a computer stamped with a retired level is refused both verbs at the gate.


def _computer(grant: str) -> RpcCaller:
    return RpcCaller(
        kind=CALLER_COMPUTER,
        connection_key="c1",
        transport=TRANSPORT_GATEWAY,
        computer_id="cmp_far",
        computer_grant=grant,
    )


@pytest.fixture
def every_kind(seeded, tmp_path, monkeypatch):
    """The seeded chat picture, a diff and a context file on disk, and one remote row."""

    diff = tmp_path / "diffs" / "patch.diff"
    diff.parent.mkdir(parents=True)
    diff.write_text("--- a\n+++ b\n", encoding="utf-8")
    soul = tmp_path / "SOUL.md"
    soul.write_text("the agent's soul\n", encoding="utf-8")
    monkeypatch.setattr(
        "agent_runtime.agents.profiles.agent_file_handles.agent_written_files",
        lambda *, limit, context_frames=(): [
            ("diff", str(diff), "text/x-diff"),
            ("context_file", str(soul), "text/markdown"),
        ][:limit],
    )
    far = "sha256:" + "d" * 64
    _far_completions(monkeypatch, far, 64)
    _shot, payload = seeded
    rows = _call(INDEX)["result"]["artifacts"]
    by_kind = {("remote" if row["remote"] else row["kind"]): row["handle"] for row in rows}
    assert set(by_kind) == {"image", "diff", "context_file", "remote"}, rows
    return by_kind, payload


@pytest.mark.parametrize("retired", ["look", "chat"])
def test_a_retired_level_computer_is_refused_the_index_and_every_fetch(every_kind, retired):
    by_kind, _payload = every_kind

    index = _call(INDEX, caller=_computer(retired))
    assert index["error"]["data"]["reason"] == REASON_SCOPE_DENIED, index
    for kind in ("image", "diff", "context_file", "remote"):
        refused = _call(GET, {"handle": by_kind[kind]}, caller=_computer(retired))
        assert refused["error"]["data"]["reason"] == REASON_SCOPE_DENIED, (kind, refused)


def test_an_account_computer_keeps_the_whole_index(every_kind):
    by_kind, _payload = every_kind

    rows = _call(INDEX, caller=_computer("account"))["result"]["artifacts"]
    assert {row["handle"] for row in rows} == set(by_kind.values())
    diff = _call(GET, {"handle": by_kind["diff"]}, caller=_computer("account"))
    assert diff["result"]["data"], diff


# ── writable: which rows THIS caller may save back ─────────────────────────────
#
# RT-FU-THE-FILE-LIST-SAYS-WHICH-CONTEXT-FILES-THE-CALLER-CAN-SAVE-BACK. ``writable`` is the write
# verb's own two answers joined: the file rule (``agent_file_handles.context_file_writable``, which
# the write refuses by) and the dispatcher's gate asked for the write verb. Killing mutations (each
# red seen 2026-11-22): drop the file-name leg of ``context_file_writable`` (the console index marks
# the skills snapshot writable); answer ``True`` from ``media._caller_may_write_context_files`` (the
# read-tier index marks SOUL.md and AGENTS.md writable, and the helper answers a retired-level computer true).


@pytest.fixture
def context_files(seeded, tmp_path, monkeypatch):
    """The chat picture, a diff, SOUL.md, AGENTS.md, the skills snapshot and one remote row."""

    rows = []
    for name, kind, media_type in (
        ("patch.diff", "diff", "text/x-diff"),
        ("SOUL.md", "context_file", "text/markdown"),
        ("AGENTS.md", "context_file", "text/markdown"),
        (".skills_prompt_snapshot.json", "context_file", "application/json"),
    ):
        path = tmp_path / "agent" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"{name} body\n", encoding="utf-8")
        rows.append((kind, str(path), media_type))
    monkeypatch.setattr("agent_runtime.agents.profiles.agent_file_handles.agent_written_files", lambda *, limit, context_frames=(): rows[:limit])
    _far_completions(monkeypatch, "sha256:" + "e" * 64, 64)
    return seeded


def _writable_by_name(artifacts: list[dict]) -> dict[str, bool]:
    return {("remote" if row["remote"] else Path(row["reference"]).name): row["writable"] for row in artifacts}


def test_a_console_callers_index_marks_soul_and_agents_writable_and_nothing_else(context_files):
    rows = _call(INDEX, caller=_device(TIER_CONSOLE))["result"]["artifacts"]

    assert _writable_by_name(rows) == {
        "SOUL.md": True,
        "AGENTS.md": True,
        ".skills_prompt_snapshot.json": False,
        "patch.diff": False,
        "stagec_proof.png": False,
        "remote": False,
    }


def test_a_caller_the_write_refuses_is_told_writable_false_on_every_row(context_files):
    from agent_runtime.serve.rpc.serve_rpc import media

    # The dispatcher refuses an unplaced caller the index itself, so the handler is asked directly:
    # the guard against the index ever reaching a caller the write refuses.
    reply = media._runtime_media_index("r1", {}, serve_rpc.RpcContext(caller=UNKNOWN_CALLER))
    by_name = _writable_by_name(reply["result"]["artifacts"])
    assert {"SOUL.md", "AGENTS.md"} <= set(by_name), by_name
    assert not any(by_name.values()), by_name


def test_the_per_caller_answer_is_the_write_verbs_gate():
    from agent_runtime.serve.rpc.serve_rpc import media

    def may(caller) -> bool:
        return media._caller_may_write_context_files(caller_context(caller))

    assert may(_device(TIER_CONSOLE)) and may(STDIO_OWNER) and may(_computer("account"))
    assert not may(_computer("look")) and not may(_computer("chat"))
    assert not may(UNKNOWN_CALLER) and not media._caller_may_write_context_files(None)
