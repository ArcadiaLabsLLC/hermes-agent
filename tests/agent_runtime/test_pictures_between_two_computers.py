"""A picture in the reply of an agent on a paired computer, opened from the computer that asked."""

from __future__ import annotations

import hashlib
import json

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_agent_messages_between_two_computers import _TELL, two_computers  # noqa: F401

#: What the pictures of this install are to an account, on a disk that does not hold them.
_PICTURES = """
import base64, hashlib, json, sys
from agent_runtime.device_media.media_handles import scope
from agent_runtime import rpc_methods
from agent_runtime.serve import handle_request
scope.artifact_for = lambda reference, **_kind: None
handle, seen = sys.argv[1], {}
for account in ("a" * 64, "b" * 64):
    def ask(verb, **params):
        return handle_request({"jsonrpc": "2.0", "id": "1", "method": verb, "params": {"client_scope": account, **params}}, None)
    rows = [row for row in ask("runtime.media.index")["result"]["artifacts"] if row["kind"] == "image"]
    got = ask("runtime.media.get", handle=handle)
    data = base64.b64decode(got["result"]["data"]) if "result" in got else b""
    seen[account[0]] = [[(row["handle"], row["remote"]) for row in rows], hashlib.sha256(data).hexdigest()]
print(json.dumps(seen))
"""


@pytest.mark.live_system_guard_bypass  # two serves and their chat owners, every root and HOME under tmp_path
@pytest.mark.timeout(420)
def test_a_picture_an_agent_on_another_computer_sends_opens_here_for_that_chats_account_alone(two_computers):  # noqa: F811
    from tests.agent_runtime.test_gateway_peer_cross_install_chat_e2e import _bound_machine, _last_json

    a, b, script = two_computers
    picture = b.base / "lamp.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
    digest = hashlib.sha256(picture.read_bytes()).hexdigest()
    _code, output = a.python("from agent_runtime.install_roots import here\nfrom agent_runtime.vocabulary import Kind\n"
                             "print(here().get(Kind.NAMESPACE))")
    there = f"machine:{_bound_machine(a, b)}/namespace:{output.split()[-1]}/persona-instance:personainst_mika_1"
    script.on("ask Mika", tool="agent_chat_send", args={"target": there, "message": "draw a lamp"})
    script.on("draw a lamp", text=f"Here it is.\n\nMEDIA:{picture}")
    script.on("You dispatched", text="She sent a picture.")
    code, output = a.python(_TELL.replace("request_id=text)", 'request_id=text, client_scope="a" * 64)'), "neko", "ask Mika")
    assert code == 0, output
    wait_for(lambda: script.heard("Here it is."), 120, interval=0.5, what="the reply in the asker's chat")

    code, output = a.python(_PICTURES, f"sha256:{digest}")
    assert code == 0, output
    assert _last_json(output) == {"a": [[[f"sha256:{digest}", True]], digest],
                                  "b": [[], hashlib.sha256(b"").hexdigest()]}
