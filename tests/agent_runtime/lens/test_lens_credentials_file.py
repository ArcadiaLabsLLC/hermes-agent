"""RT-LENS-CREDENTIAL-PREVIEW — Lens credentials live in a fork-owned 0600 file, never the pool.

Owner ruling 2026-10-18: upstream's dashboard ``GET /api/credentials/pool`` lists every
credential-pool slice with a ``redact_key`` token preview, and a Lens credential is
write-only (set / not set / rotated, never any part of the value). So the values live
in ``HERMES_HOME/lens/credentials.json`` (0600) behind the
``lens.credentials`` API.

Gates:

* after ``set_credential`` the dashboard's pool listing shows no ``lens`` slice and
  no fragment of the value (the defect: ``token_preview`` showed head and tail);
* every Lens read path answers presence and rotation only.
"""

from __future__ import annotations

import asyncio
import json
import os
import stat

from agent_runtime.lens.credentials import (
    credential_status,
    credentials_path,
    resolve_credential,
    set_credential,
)

HOST = "https://status.example.invalid:443"
SECRET = "zq7Wx-9cJq-Kp4Rv"  # no English word: a 4-char fragment must not match shipped text ("only" is in the default rules)


def _fragments() -> list[str]:
    # redact_key's preview is head 4 + tail 4; any 4-character run of the value is a leak.
    return [SECRET[i:i + 4] for i in range(len(SECRET) - 3)]


def _leaks(text: str) -> list[str]:
    return [fragment for fragment in _fragments() if fragment in text]


def _dashboard_pool() -> str:
    from hermes_cli.web_routers.ops import list_credential_pool

    return json.dumps(asyncio.run(list_credential_pool()))


def test_a_lens_credential_never_reaches_the_dashboard_pool_listing():
    set_credential("status-token", owner=None, scheme="bearer", secret=SECRET, host=HOST)
    listing = _dashboard_pool()
    assert '"lens"' not in listing and _leaks(listing) == []
    assert resolve_credential("status-token", owner=None, host=HOST).secret == SECRET  # still resolvable for a read


def test_the_file_is_under_the_home_and_private():
    set_credential("db", owner=None, scheme="basic", secret=SECRET, username="watcher", host=HOST)
    path = credentials_path()
    assert path.parent.name == "lens" and path.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_every_lens_read_path_answers_presence_and_rotation_only():
    from agent_runtime.serve_methods import serve_rpc

    def call(method: str, params: dict) -> dict:
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})

    manifest = {"version": 1, "monitor_id": "status",
                "feeds": [{"version": 1, "id": "api", "kind": "http_json", "interval_ms": 5000,
                           "source": {"url": "https://status.example.invalid/h", "selector": "$.cpu"},
                           "credential_ref": "k"}],
                "rules": [], "automation": {"level": "notify", "when": "urgent", "daily_turn_cap": 0},
                "persona_id": None}
    # The sheet's order: the monitor first, then its sign-in (saved for the address the monitor reads).
    replies = [call("runtime.lens.create", {"manifest": manifest})]
    replies.append(call("runtime.lens.credential.set", {"ref": "k", "scheme": "bearer", "secret": SECRET}))
    rotated_at = replies[-1]["result"]["rotated_at"]
    replies.append(call("runtime.lens.get", {"monitor_id": "status"}))
    assert replies[-1]["result"]["credentials"] == [{"feed_id": "api", "ref": "k", "set": True, "host": HOST,
                                                     "rotated_at": rotated_at}]
    assert _leaks(json.dumps(replies) + json.dumps(credential_status("k", owner=None, host=HOST))
                  + repr(resolve_credential("k", owner=None, host=HOST))) == []


def test_version_two_sign_ins_stay_operator_only_through_the_first_account_write():
    from agent_runtime.lens.credentials import CredentialRefusal

    legacy = {"k": [{"scheme": "bearer", "secret": SECRET, "host": HOST}]}
    path = credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 2, "credentials": legacy}), encoding="utf-8")
    account = "a" * 64
    assert resolve_credential("k", owner=account, host=HOST) is CredentialRefusal.MISSING
    set_credential("k", owner=account, scheme="bearer", secret="fresh", host=HOST)
    assert resolve_credential("k", owner=account, host=HOST).secret == "fresh"
    assert resolve_credential("k", owner=None, host=HOST).secret == SECRET
    assert json.loads(path.read_bytes())["credentials"] == legacy


def test_pruning_and_revoking_preserve_colliding_refs_across_directions_and_accounts():
    from agent_runtime.lens.credentials import CredentialRefusal, forget_credential

    alice, bob = "a" * 64, "b" * 64
    ref = "ingress:r1"
    for owner, secret in ((alice, "route-a"), (bob, "route-b")):
        set_credential(ref, owner=owner, scheme="bearer", host=None, secret=secret)
    set_credential(ref, owner=alice, scheme="bearer", host=HOST, secret=SECRET, live_hosts={HOST})
    assert resolve_credential(ref, owner=alice, host=None).secret == "route-a"
    assert forget_credential(ref, owner=alice)
    assert resolve_credential(ref, owner=alice, host=None) is CredentialRefusal.HOST_MISMATCH
    assert resolve_credential(ref, owner=alice, host=HOST).secret == SECRET
    assert resolve_credential(ref, owner=bob, host=None).secret == "route-b"
