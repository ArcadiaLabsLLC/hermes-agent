"""An agent asks one on a paired computer while both run their chats on the session owner: one request there and one reply
here, though the serve that sent it was killed and started again (``agent_runtime.agent_requests``); and a picture in such
a reply, opened from the computer that asked. Two scratch installs, each a real serve and its chat owner."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime._serve_fixtures import together
from tests.agent_runtime.test_agent_messages_on_the_session_owner import ASK, REPLY
from tests.agent_runtime.test_how_a_request_ended import KEY, REFUSED, _Endings
from tests.agent_runtime.two_computers import _TELL, _WAITING, two_computers  # noqa: F401 (the fixture)

#: What the pictures of this install are to an account, on a disk that does not hold them.
_PICTURES = """
import base64, hashlib, json, sys
from agent_runtime.device_media.media_handles import scope
from agent_runtime import rpc_methods
from agent_runtime.serve_methods import handle_request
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
@pytest.mark.timeout(150)
def test_a_request_to_an_agent_on_another_computer_comes_back_once_though_the_serve_that_sent_it_died(two_computers):  # noqa: F811
    from tests.agent_runtime.test_gateway_peer_two_roots_e2e import _EXECUTE_SOURCE, _bound_machine, _last_json

    a, b, script, there = two_computers
    script.on("ask Mika", tool="agent_chat_send", args={"target": there, "message": ASK})
    asked_again = threading.Event()
    script.on(ASK, until=asked_again, text=REPLY)
    code, output = a.python(_TELL, "neko", "ask Mika")
    assert code == 0, output
    chat = _last_json(output)["chat"]
    while not script.heard(ASK):
        time.sleep(0.2)
    a.process.kill()
    a.process.wait()
    a.start()
    threading.Timer(4, asked_again.set).start()  # the new serve has asked after the running turn (each 5 s, 1 s in)

    wait_for(lambda: script.heard(REPLY), 120, interval=0.1, what="the reply in the sender's chat")
    replied = time.monotonic()
    installs = [computer.ready["install"]["install_id"] for computer in (a, b)]

    def last_turn(computer, name):
        [path] = (computer.base / "home" / "profiles" / name / "turn_facts").glob("*.jsonl")
        fact = json.loads(path.read_text().splitlines()[-1])
        return fact["origin"].get("sender", {}).get("id"), fact["session_id"]

    wait_for(lambda: last_turn(a, "neko") == (f"agent:{installs[1]}", chat), 120, interval=0.1,
             what="the reply's own turn facts")
    assert last_turn(b, "mika")[0] == f"agent:{installs[0]}"
    assert not list((a.root / "run_records").glob("[!.]*"))  # nothing owed; a killed write may leave its .tmp

    # A computer that still chats the old way stays on its call and reads the reply there, or the refusal.
    machine, asks = _bound_machine(a, b), {"personainst_mika_1": REPLY, "dev": "unknown persona dev"}
    script.on("Stage 7 acceptance", sleep=2, text=REPLY)  # longer than the 1 s in which the other side looks again
    for (code, output), said in zip(together(*(lambda target=target: a.python(
            _EXECUTE_SOURCE.replace("persona-instance:dev", f"persona-instance:{target}"), machine,
            f"agent-dispatch-{target}", "peer.agent_chat.execute") for target in asks)), asks.values()):
        assert code == 0, output
        payload = _last_json(output)["payload"]
        assert said in (payload["reply"] if payload["ok"] else payload["error"]), payload

    time.sleep(max(0.0, replied + 8 - time.monotonic()))  # the serve has asked and delivered once more, had it any left
    asked = [body for body in script.heard(ASK) if "You dispatched" not in json.dumps(body["messages"][-1])]
    assert (len(asked), len(script.heard(REPLY))) == (1, 1)

    # A question she ends her turn with is answered in its thread, by this computer and no other.
    script.model.requests.clear()
    script.on("ask about the lamp", tool="agent_chat_send", args={"target": there, "message": "light a lamp"})
    script.on("light a lamp", tool="clarify", sleep=4,  # past the 3 s the first call stays on
              args={"questions": [{"question": "Which lamp?"}]})
    code, output = a.python(_TELL, "neko", "ask about the lamp")
    assert code == 0, output
    sent = wait_for(lambda: re.findall(r'dispatch_id\W+(dispatch-\w+)', json.dumps(script.model.requests)), 90,
                    interval=0.2, what="the request's handle")
    token = f"dispatch:{installs[0]}:{sent[0]}"
    script.on("Which lamp?", tool="agent_chat_send", args={"target": there, "message": "the red one", "clarify_token": token})
    answered = wait_for(lambda: script.heard("the red one"), 90, interval=0.1, what="the answer in the question's thread")
    assert "light a lamp" in json.dumps(answered[0]["messages"][:-1])

    # Mika's chats run on Off, which is her own computer's word: a request from another computer asks first.
    folder = b.base / "wanted"
    folder.mkdir()
    config = b.base / "home" / "profiles" / "mika" / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "approvals:\n  mode: 'off'\n", encoding="utf-8")
    script.on("tidy up", tool="agent_chat_send", args={"target": there, "message": "wipe the folder"})
    script.on("wipe the folder", tool="terminal", args={"command": f"rm -rf {folder}"})
    code, output = a.python(_TELL, "neko", "tidy up")
    assert code == 0, output
    wait_for(lambda: _last_json(b.python(_WAITING)[1])["asked"] == ["approval"], 60, interval=0.1, what="the approval")
    assert folder.exists()

    # And its sender stops it there.
    sent = re.findall(r'dispatch_id\W+(dispatch-\w+)', json.dumps(script.model.requests))[-1]
    code, output = a.python("import sys\nfrom agent_runtime import agent_requests\nfrom agent_runtime.agent_requests import "
                            "agent_chat_dispatch, install_owner_route\ninstall_owner_route(agent_requests)\n"
                            "print(agent_chat_dispatch.request_cancel(sys.argv[1])['outcome'])", sent)
    assert code == 0 and "stopping" in output, output
    wait_for(lambda: script.heard("stopped before it replied"), 60, interval=0.1, what="the stop told to the sender")
    assert folder.exists() and _last_json(b.python(_WAITING)[1])["asked"] == []


@pytest.mark.live_system_guard_bypass  # as above
@pytest.mark.timeout(150)
def test_the_asker_elsewhere_reads_a_refusal_and_a_job_still_running_without_the_other_computers_folders(two_computers):  # noqa: F811
    a, b, script, there = two_computers
    command = "sleep 120 # as /home/ada/.config/keys/auth.json says"
    script = _Endings(script.model, {"use the old key": [REFUSED], "start the long one": [
        {"tool": "terminal", "args": {"command": command, "background": True}}, {"text": "Started it."}]})

    def told(words):
        script.on(f"ask Mika to {words}", tool="agent_chat_send", args={"target": there, "message": words})
        code, output = a.python(_TELL, "neko", f"ask Mika to {words}")
        assert code == 0, output
        said = wait_for(lambda: next((body["messages"][-1]["content"] for body in script.heard("BACKGROUND DISPATCH COMPLETE")
                                      if f"asked them:\n{words}\n" in body["messages"][-1]["content"]), None), 120,
                        interval=0.1, what=f"the answer to {words!r}")
        assert KEY not in said and "/home/ada" not in said, said
        return said

    # MUTATION: send the error or the command as it is and this computer's agent reads a folder of the other's.
    refused = told("use the old key")
    assert "Status: error" in refused and "bad key" in refused and "…/auth.json" in refused, refused
    # MUTATION: leave the jobs out of the answer and the asker takes the reply for the whole of the work.
    started = told("start the long one")
    assert "Started it." in started and "Still running after their turn ended (1):" in started, started
    assert "sleep 120 # as …/auth.json says" in started, started


@pytest.mark.live_system_guard_bypass  # as above
@pytest.mark.timeout(150)
def test_a_picture_an_agent_on_another_computer_sends_opens_here_for_that_chats_account_alone(two_computers):  # noqa: F811
    from tests.agent_runtime.test_gateway_peer_two_roots_e2e import _last_json

    a, b, script, there = two_computers
    picture = b.base / "lamp.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
    digest = hashlib.sha256(picture.read_bytes()).hexdigest()
    script.on("ask Mika for a lamp", tool="agent_chat_send", args={"target": there, "message": "draw a lamp"})
    script.on("draw a lamp", text=f"Here it is.\n\nMEDIA:{picture}")
    script.on("You dispatched", text="She sent a picture.")
    code, output = a.python(_TELL.replace("request_id=text)", 'request_id=text, client_scope="a" * 64)'), "neko", "ask Mika for a lamp")
    assert code == 0, output
    wait_for(lambda: script.heard("Here it is."), 120, interval=0.1, what="the reply in the asker's chat")

    code, output = a.python(_PICTURES, f"sha256:{digest}")
    assert code == 0, output
    assert _last_json(output) == {"a": [[[f"sha256:{digest}", True]], digest],
                                  "b": [[], hashlib.sha256(b"").hexdigest()]}
