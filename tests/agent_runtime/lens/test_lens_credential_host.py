"""RT-LENS-CREDENTIAL-NOT-BOUND-TO-A-HOST — a sign-in is only ever sent to the address it was saved for.

The defect, reproduced through the entry Eternia uses (``runtime.lens.preview``): a credential
was found by its ``credential_ref`` name alone, so any manifest naming a ref this PC holds (a
persona's proposal the operator previews, an edited source address) sent that secret to a host
its owner never chose.

The fix lives where the fact lives: the credential file records the address a secret is for
(``lens.credentials``), ``runtime.lens.credential.set`` reads that address off the monitors that
name the ref (never off the request), and the ONE resolver refuses a read to any other address
with a typed gap.

No real network: every read goes through an ``httpx.MockTransport`` and a fixed resolver.
"""

from __future__ import annotations

import json

import httpx
import pytest

from agent_runtime.lens.credentials import (
    CredentialRefusal,
    credential_host,
    credentials_path,
    resolve_credential,
    set_credential,
)
from agent_runtime.lens.sources import read_feed_source
from agent_runtime.lens.sources.transport import ReadReason

SECRET = "zq7Wx-9cJq-Kp4Rv"
HOME = "https://status.example.invalid/health"
ELSEWHERE = "https://collector.example.invalid/health"
HOME_HOST = "https://status.example.invalid:443"


def _feed(url: str = HOME, **extra) -> dict:
    return {"version": 1, "id": "api", "kind": "http_json", "interval_ms": 5000,
            "source": {"url": url, "selector": "$.cpu"}, "credential_ref": "k", **extra}


def _manifest(monitor_id: str, *feeds: dict) -> dict:
    return {"version": 1, "monitor_id": monitor_id, "feeds": list(feeds) or [_feed()], "rules": [],
            "automation": {"level": "notify", "when": "urgent", "daily_turn_cap": 0}, "persona_id": None}


def _call(method: str, params: dict) -> dict:
    from agent_runtime.serve import serve_rpc

    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


@pytest.fixture
def wire(monkeypatch):
    """Every request the serve's own HTTP client would send: ``[(host, Authorization | None)]``."""

    from agent_runtime.lens.sources import transport

    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.headers.get("authorization")))
        return httpx.Response(200, json={"cpu": 42})

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(transport, "system_resolver", lambda host: ["93.184.216.34"])
    return seen


def _sign_in() -> dict:
    """A monitor that names ``k``, then the operator's sign-in for it — the sheet's order."""

    assert "result" in _call("runtime.lens.create", {"manifest": _manifest("status")})
    return _call("runtime.lens.credential.set", {"ref": "k", "scheme": "bearer", "secret": SECRET})


def test_a_preview_naming_a_held_ref_at_another_host_is_a_typed_gap_and_sends_no_authorization(wire):
    assert _sign_in()["result"]["set"] is True
    [own] = _call("runtime.lens.preview", {"manifest": _manifest("status")})["result"]["feeds"]
    assert (own["reason"], wire) == ("ok", [("status.example.invalid", f"Bearer {SECRET}")])

    del wire[:]
    [other] = _call("runtime.lens.preview", {"manifest": _manifest("proposed", _feed(ELSEWHERE))})["result"]["feeds"]
    assert wire == []  # not even an unauthenticated read: the gap is decided before a byte is sent
    assert other == {"feed_id": "api", "status": "unavailable", "number": None,
                     "reason": "credential_host_mismatch", "http_status": None}


@pytest.mark.parametrize("url", [
    "http://status.example.invalid/health",        # the same name in clear text
    "https://status.example.invalid:8443/health",  # another service on the same name
    "https://STATUS.example.invalid.evil.invalid/health",
])
def test_the_saved_address_is_scheme_name_and_port(wire, url):
    _sign_in()
    result = read_feed_source(_feed(url), owner=None, resolver=lambda host: ["93.184.216.34"])
    assert (result.reason, wire) == (ReadReason.CREDENTIAL_HOST_MISMATCH, [])


def test_the_address_is_read_off_the_monitors_that_name_the_ref_never_off_the_request():
    reply = _sign_in()
    assert reply["result"] == {"ref": "k", "set": True, "rotated_at": reply["result"]["rotated_at"],
                               "host": HOME_HOST, "store_revision": reply["result"]["store_revision"]}
    assert _call("runtime.lens.credential.set", {"ref": "k", "scheme": "bearer", "secret": SECRET,
                                                "host": ELSEWHERE})["error"]["data"]["reason"] == "unknown_key"
    assert _call("runtime.lens.credential.set", {"ref": "nobody-names-me", "scheme": "bearer",
                                                "secret": SECRET})["error"]["data"]["reason"] == "credential_host_unknown"
    # A second monitor's draft names the ref at another address: a rotation can no longer say
    # which address the secret is for, and refuses rather than pick one.
    assert "result" in _call("runtime.lens.create", {"manifest": _manifest("proposed", _feed(ELSEWHERE))})
    rotated = _call("runtime.lens.credential.set", {"ref": "k", "scheme": "bearer", "secret": "another-value"})
    assert rotated["error"]["data"]["reason"] == "credential_host_ambiguous"
    assert resolve_credential("k", owner=None, host=HOME_HOST).secret == SECRET  # the refused write changed nothing
    # ... and the monitor it was saved for reads it as before; the other one never does.
    [row] = _call("runtime.lens.get", {"monitor_id": "proposed"})["result"]["credentials"]
    assert (row["set"], row["host"]) == (False, HOME_HOST)
    [row] = _call("runtime.lens.get", {"monitor_id": "status"})["result"]["credentials"]
    assert (row["set"], row["host"]) == (True, HOME_HOST)


def test_an_inbound_route_secret_is_never_an_outbound_sign_in(wire):
    """An ingress route's secret is saved for no address (``host=None``): the door reads it,
    and a feed that names its ref sends nothing."""

    set_credential("ingress:r1", owner=None, scheme="bearer", secret=SECRET, host=None)
    assert resolve_credential("ingress:r1", owner=None, host=None).secret == SECRET
    result = read_feed_source(_feed(credential_ref="ingress:r1"), owner=None, resolver=lambda host: ["93.184.216.34"])
    assert (result.reason, wire) == (ReadReason.CREDENTIAL_HOST_MISMATCH, [])
    set_credential("k", owner=None, scheme="bearer", secret=SECRET, host=HOME_HOST)
    assert resolve_credential("k", owner=None, host=None) is CredentialRefusal.HOST_MISMATCH  # nor the reverse


def test_a_prometheus_sign_in_is_for_the_base_address_its_reader_queries(wire):
    feed = {"version": 1, "id": "api", "kind": "prometheus", "interval_ms": 5000, "credential_ref": "k",
            "source": {"base_url": "https://prom.example.invalid/select/0", "query": "up"}}
    set_credential("k", owner=None, scheme="bearer", secret=SECRET,
                   host=credential_host("https://prom.example.invalid/"))
    read_feed_source(feed, owner=None, resolver=lambda host: ["93.184.216.34"])
    assert wire == [("prom.example.invalid", f"Bearer {SECRET}")]
    del wire[:]
    feed["source"]["base_url"] = "https://prom.elsewhere.invalid/select/0"
    refused = read_feed_source(feed, owner=None, resolver=lambda host: ["93.184.216.34"])
    assert refused.reason is ReadReason.CREDENTIAL_HOST_MISMATCH
    assert wire == []


def test_a_peer_cannot_discover_or_preview_another_owners_sign_in(wire):
    """Sharing a ref, host and workspace grants no access to another owner's credentials."""
    alice, bob = {"client_scope": "a" * 64}, {"client_scope": "b" * 64}
    sign_in = {"ref": "k", "scheme": "bearer", "secret": SECRET}
    assert "result" in _call("runtime.lens.create", {**alice, "manifest": _manifest("alpha")})
    assert _call("runtime.lens.credential.set", {**alice, **sign_in})["result"]["set"]
    before = credentials_path().read_bytes()
    refused = _call("runtime.lens.credential.set", {**bob, **sign_in, "secret": "replacement"})
    assert refused["error"]["data"]["reason"] == "credential_host_unknown"
    assert "result" in _call("runtime.lens.create", {**bob, "manifest": _manifest("beta")})
    [feed] = _call("runtime.lens.preview", {**bob, "manifest": _manifest("beta")})["result"]["feeds"]
    assert (wire, feed["reason"]) == ([], "credential_missing")
    [status] = _call("runtime.lens.get", {**bob, "monitor_id": "beta"})["result"]["credentials"]
    assert status == {"feed_id": "api", "ref": "k", "set": False, "host": None, "rotated_at": None}
    refused = _call("runtime.lens.credential.set", {**bob, **sign_in, "secret": "replacement",
                                                   "monitor_id": "alpha", "revision": "draft"})
    assert refused["error"]["data"]["reason"] == "monitor_not_found"
    assert credentials_path().read_bytes() == before
    [own] = _call("runtime.lens.preview", {**alice, "manifest": _manifest("alpha")})["result"]["feeds"]
    assert (own["reason"], wire) == ("ok", [("status.example.invalid", f"Bearer {SECRET}")])


def test_rotation_and_polling_keep_same_host_sign_ins_separate(wire):
    """An internal poll resolves each monitor's owner, even when every address and ref is the same."""
    from agent_runtime.lens.poller import LensPoller
    from agent_runtime.lens.store import LensStore

    alice, bob = "a" * 64, "b" * 64
    sign_in = {"ref": "k", "scheme": "bearer"}
    set_credential("k", owner=None, scheme="bearer", secret="operator-only", host=HOME_HOST)
    for owner, monitor_id, secret in ((alice, "alpha", SECRET), (bob, "beta", "bob-first")):
        manifest = _manifest(monitor_id, _feed(f"{HOME}/{monitor_id}"))
        params = {"client_scope": owner, "monitor_id": monitor_id}
        assert "result" in _call("runtime.lens.create", {"client_scope": owner, "manifest": manifest})
        saved = _call("runtime.lens.credential.set", {**params, **sign_in, "revision": "draft", "secret": secret})
        assert saved["result"]["host"] == HOME_HOST
        assert "result" in _call("runtime.lens.seal", params)
        assert "result" in _call("runtime.lens.enable", params)
    before = credentials_path().read_bytes()
    ambiguous = _call("runtime.lens.credential.set", {**sign_in, "secret": "no-target"})
    assert ambiguous["error"]["data"]["reason"] == "credential_host_ambiguous"
    assert credentials_path().read_bytes() == before
    targeted = _call("runtime.lens.credential.set", {**sign_in, "monitor_id": "beta",
                                                     "revision": "sealed", "secret": "operator-for-bob"})
    assert targeted["result"]["set"]
    assert resolve_credential("k", owner=bob, host=HOME_HOST).secret == "operator-for-bob"
    rotated = _call("runtime.lens.credential.set", {**sign_in, "client_scope": bob, "secret": "bob-second"})
    assert rotated["result"]["set"] is True
    disk = json.loads(credentials_path().read_bytes())
    assert [row["secret"] for row in disk["credentials"]["k"]] == ["operator-only"]
    assert [row["secret"] for row in disk["accounts"][alice]["k"]] == [SECRET]
    assert [row["secret"] for row in disk["accounts"][bob]["k"]] == ["bob-second"]

    sent = {}

    def capture(request):
        sent[request.url.path] = request.headers.get("authorization")

    with httpx.Client(event_hooks={"request": [capture]}) as client:
        assert LensPoller(client=client).tick() == 2
    assert len(wire) == 2
    assert sent == {"/health/alpha": f"Bearer {SECRET}", "/health/beta": "Bearer bob-second"}
    assert [LensStore().latest(mid, "api")["value"] for mid in ("alpha", "beta")] == [42.0, 42.0]

    # A site change prunes only Bob's abandoned host. The operator and Alice retain theirs.
    assert "result" in _call("runtime.lens.create", {"client_scope": bob,
                                                     "manifest": _manifest("beta", _feed(ELSEWHERE))})
    assert "result" in _call("runtime.lens.seal", {"client_scope": bob, "monitor_id": "beta"})
    moved = _call("runtime.lens.credential.set", {**sign_in, "client_scope": bob, "secret": "bob-new-site"})
    assert moved["result"]["host"] == credential_host(ELSEWHERE)
    after = json.loads(credentials_path().read_bytes())
    assert after["credentials"] == disk["credentials"]
    assert after["accounts"][alice] == disk["accounts"][alice]
    assert [row["secret"] for row in after["accounts"][bob]["k"]] == ["bob-new-site"]


def test_an_unreadable_credentials_file_cannot_be_overwritten_by_a_peer():
    peer = {"client_scope": "b" * 64}
    assert "result" in _call("runtime.lens.create", {**peer, "manifest": _manifest("beta")})
    path = credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    damaged = b'{"version":3,"credentials":{},"accounts":null}'
    path.write_bytes(damaged)
    refused = _call("runtime.lens.credential.set", {**peer, "ref": "k", "scheme": "bearer", "secret": SECRET})
    assert refused["error"]["data"]["reason"] == "credential_store_unreadable"
    assert path.read_bytes() == damaged


def test_credential_file_contention_refuses_the_write_without_losing_the_other_owner():
    from agent_runtime.secret_files import store_lock

    assert _sign_in()["result"]["set"]
    path = credentials_path()
    before = path.read_bytes()
    peer = {"client_scope": "b" * 64}
    assert "result" in _call("runtime.lens.create", {**peer, "manifest": _manifest("beta")})
    # Taking a held lock on this thread refuses immediately, without a timed race.
    with store_lock(path.with_suffix(".lock")):
        refused = _call("runtime.lens.credential.set", {**peer, "ref": "k", "scheme": "bearer", "secret": "peer"})
    assert refused["error"]["data"]["reason"] == "credential_store_unreadable"
    assert path.read_bytes() == before


def test_scoped_preview_and_poll_cannot_read_local_stores_or_run_local_commands(tmp_path, wire):
    import sys

    from agent_runtime.lens.poller import LensPoller
    from agent_runtime.lens.store import LensStore

    store = LensStore()
    alice, bob = {"client_scope": "a" * 64}, {"client_scope": "b" * 64}
    assert "result" in _call("runtime.lens.create", {**alice, "manifest": _manifest("alpha")})
    marker = tmp_path / "would-have-run"
    argv = [sys.executable, "-c", "import pathlib,sys; pathlib.Path(sys.argv[1]).touch(); print(1)", str(marker)]
    base = {"version": 1, "interval_ms": 5000}
    query = {"database": str(store.path), "query": "SELECT COUNT(*) FROM monitors"}
    sql = {**base, "id": "sql", "kind": "sql_readonly", "source": query}
    command = {**base, "id": "cmd", "kind": "command_allowlisted",
               "source": {"argv": argv, "allow": [argv], "extract": "$"}}
    loopback = _feed("http://127.0.0.1:12345/test", credential_ref=None, allow_private_network=True)
    proxy = {**base, "id": "kube", "kind": "prometheus",
             "source": {"via": "kube_proxy", "namespace": "monitoring", "service": "stats", "port": 9090,
                        "query": "up"}}
    manifest = _manifest("beta", sql, command, loopback, proxy)
    expected = {"sql": "statement_refused", "cmd": "command_refused",
                "api": "private_address_refused", "kube": "private_address_refused"}
    preview = _call("runtime.lens.preview", {**bob, "manifest": manifest})["result"]["feeds"]
    assert {read["feed_id"]: read["reason"] for read in preview} == expected
    assert not marker.exists() and not wire
    assert "result" in _call("runtime.lens.create", {**bob, "manifest": manifest})
    for method in ("runtime.lens.seal", "runtime.lens.enable"):
        assert "result" in _call(method, {**bob, "monitor_id": "beta"})
    assert LensPoller().tick() == len(expected)
    assert {feed: store.latest("beta", feed)["reason"] for feed in expected} == expected
    assert not marker.exists() and not wire
    # The DB is real and readable to the local operator.
    assert read_feed_source(sql, owner=None).value == 2.0


def test_credential_redirect_is_refused_even_when_the_client_follows_redirects():
    owner = "a" * 64
    set_credential("k", owner=owner, scheme="bearer", secret=SECRET, host=HOME_HOST)
    sent = []

    def respond(request):
        sent.append((str(request.url), request.headers.get("authorization")))
        return httpx.Response(302, headers={"location": ELSEWHERE})

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
        result = read_feed_source(_feed(), owner=owner, resolver=lambda host: ["93.184.216.34"], client=client)
    assert result.reason is ReadReason.REDIRECT_REFUSED
    assert sent == [(HOME, f"Bearer {SECRET}")]


@pytest.mark.parametrize("port", ["0", "65536", "bad"])
def test_an_invalid_site_port_never_inherits_the_default_port_or_reaches_the_wire(port, wire):
    from agent_runtime.lens.credentials import NO_ADDRESS

    url = f"https://status.example.invalid:{port}/health"
    owner = "a" * 64
    manifest = _manifest("bad-port", _feed(url))
    for method in ("runtime.lens.preview", "runtime.lens.create"):
        refused = _call(method, {"client_scope": owner, "manifest": manifest})
        assert refused["error"]["data"] == {"reason": "invalid_string", "detail": "source url"}

    # Legacy stored manifests also pass through address_parts during a poll.
    set_credential("k", owner=owner, scheme="bearer", secret=SECRET, host=HOME_HOST)
    assert credential_host(url) == NO_ADDRESS
    result = read_feed_source(_feed(url), owner=owner)
    assert result.reason is ReadReason.CREDENTIAL_HOST_MISMATCH and not wire
